import json
import urllib.error
import urllib.request
from datetime import datetime, timezone

import streamlit as st
from google import genai
from supabase import create_client

APP_NAME = "Bony Polymers | Enquiry Intelligence"
DEFAULT_MODEL = "gemini-3.5-flash-lite"

FIELDS = [
    ("customer_name", "Customer / company name"),
    ("customer_contact", "Customer contact details"),
    ("product_category", "Product / component"),
    ("application", "Intended application"),
    ("dimensions", "Dimensions / drawing reference"),
    ("material_requirement", "Material requirement"),
    ("quantity", "Quantity / expected demand"),
    ("drawing_or_specification", "Drawing / specification availability"),
    ("quality_requirements", "Quality requirements / standards"),
    ("performance_expectations", "Performance expectations"),
    ("special_requirements", "Other requirements"),
    ("enquiry_summary", "Enquiry summary"),
    ("enquiry_category", "AI-suggested enquiry category"),
    ("priority_level", "AI-suggested priority"),
    ("recommended_product_category", "AI-suggested product category"),
]

FLAG_FIELDS = [
    "missing_information",
    "ambiguities",
    "conflicting_information",
    "clarification_questions",
]

FLAG_LABELS = {
    "missing_information": "Potentially missing information",
    "ambiguities": "Ambiguities",
    "conflicting_information": "Conflicting information",
    "clarification_questions": "Suggested clarification questions",
}

STATUSES = ["Pending", "Under Review", "Completed"]

# Fictional identities for the academic prototype. These .invalid addresses
# cannot receive email; Make will map each category to a controlled test inbox.
MANAGER_DIRECTORY = {
    "Automotive Components": {
        "name": "Rahul Mehta (Demo Manager)",
        "email": "rahul.mehta@bony-demo.invalid",
    },
    "Railway Friction Products": {
        "name": "Arjun Malhotra (Demo Manager)",
        "email": "arjun.malhotra@bony-demo.invalid",
    },
    "Industrial Hoses": {
        "name": "Karan Verma (Demo Manager)",
        "email": "karan.verma@bony-demo.invalid",
    },
    "Injection Moulded Components": {
        "name": "Neha Kapoor (Demo Manager)",
        "email": "neha.kapoor@bony-demo.invalid",
    },
    "Rubber and Polymer Compounds": {
        "name": "Vikram Sethi (Demo Manager)",
        "email": "vikram.sethi@bony-demo.invalid",
    },
    "Extruded Products": {
        "name": "Ananya Sharma (Demo Manager)",
        "email": "ananya.sharma@bony-demo.invalid",
    },
}

INSTRUCTIONS = """
You are an enquiry-structuring assistant for Bony Polymers, a B2B manufacturer.
Organise only information explicitly stated in the customer enquiry.
Never decide manufacturing feasibility, select materials, approve specifications,
estimate prices or lead times, or invent missing details.

Return one JSON object with exactly these keys:
customer_name, customer_contact, product_category, application, dimensions,
material_requirement, quantity, drawing_or_specification, quality_requirements,
performance_expectations, special_requirements, enquiry_summary,
enquiry_category, priority_level, recommended_product_category,
missing_information, ambiguities, conflicting_information, clarification_questions.

For scalar fields not explicitly present, use "Not provided" except the three
classification fields below. Use exactly one enquiry_category from:
"Quotation Request", "New Product Development", "Repeat Order", "Sample Request",
"Technical Clarification", "Quality Complaint", "General Enquiry".
Use exactly one priority_level: "High", "Medium", or "Low".
Use exactly one recommended_product_category from this list:
"Automotive Components", "Railway Friction Products", "Industrial Hoses",
"Injection Moulded Components", "Rubber and Polymer Compounds",
"Extruded Products", or "Other / Needs Review".

Choose the product category based on the component or product the customer is
actually enquiring about, using the application and technical details as supporting
evidence. Do not classify solely from a broad industry mention. If the enquiry
mentions multiple product types, the product is unclear, or evidence is insufficient,
choose "Other / Needs Review" and explain the uncertainty in ambiguities.
Do not invent a product category or force an uncertain enquiry into one of the six.

Classify priority conservatively using only evidence in the enquiry. High means an
explicit urgent deadline, production disruption, or serious quality issue is stated.
Medium means an active quotation, sample, or technical requirement is stated without
clear urgency. Low means a general enquiry with no immediate deadline or operational
issue. Do not infer urgency merely because a customer requests a quotation.

Use arrays for missing_information, ambiguities, conflicting_information,
and clarification_questions. Be conservative: not every field is mandatory for
every product. Describe conflicts without choosing a value. Ask neutral questions.
Return JSON only.
"""

SAMPLE = """Subject: Requirement for Rubber Suspension Bushes

Hello Team,

We are looking for a supplier for rubber suspension bushes for an upcoming
passenger vehicle project. The component will be used in a suspension assembly.
Our estimated requirement is 5,000 pieces per month. Please confirm whether you
manufacture this type of component and share the next steps.

Regards,
Procurement Team
"""


def get_supabase_client():
    url = st.secrets.get("SUPABASE_URL", "")
    key = st.secrets.get("SUPABASE_KEY", "")
    if not url or not key:
        return None
    return create_client(url, key)


def send_to_make(record):
    """Send a saved Supabase enquiry to the Make custom webhook."""
    webhook_url = st.secrets.get("MAKE_WEBHOOK_URL", "")
    if not webhook_url:
        return False, "MAKE_WEBHOOK_URL is not configured in Streamlit Secrets."

    payload = {
        "event": "new_enquiry_saved",
        "record_id": record.get("id"),
        "enquiry": record,
        "sent_at": datetime.now(timezone.utc).isoformat(),
    }
    request = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            response_body = response.read().decode("utf-8", errors="replace")
            if 200 <= response.status < 300:
                return True, response_body
            return False, f"Make returned HTTP {response.status}: {response_body[:300]}"
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        return False, f"Make returned HTTP {exc.code}: {detail[:300]}"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def normalise_result(result):
    for key, _ in FIELDS:
        result.setdefault(key, "Not provided")
    for key in FLAG_FIELDS:
        result.setdefault(key, [])
        if not isinstance(result[key], list):
            result[key] = [str(result[key])]

    valid_categories = set(MANAGER_DIRECTORY) | {"Other / Needs Review"}
    category = result.get("recommended_product_category")
    if category not in valid_categories:
        category = "Other / Needs Review"
        result["ambiguities"].append(
            "Product category was missing or outside the approved list; manual review is required."
        )
    result["recommended_product_category"] = category
    return result


def build_database_record(result, original_enquiry):
    record = {key: result.get(key, "Not provided") for key, _ in FIELDS}
    record["original_enquiry"] = original_enquiry
    for key in FLAG_FIELDS:
        record[key] = result.get(key, [])
    record["status"] = "Pending"
    # Retain the legacy field used by the earlier prototype.
    record["review_status"] = "Pending"
    category = result.get("recommended_product_category", "Other / Needs Review")
    manager = MANAGER_DIRECTORY.get(category)
    record["assigned_manager_name"] = manager["name"] if manager else None
    record["assigned_manager_email"] = manager["email"] if manager else None
    record["assignment_status"] = "Assigned (Demo)" if manager else "Needs Manual Review"
    record["updated_at"] = datetime.now(timezone.utc).isoformat()
    return record


def safe_text(value):
    if value is None or value == "":
        return "Not provided"
    return str(value)


def fetch_enquiries(db):
    response = (
        db.table("enquiries")
        .select("*")
        .order("created_at", desc=True)
        .execute()
    )
    return response.data or []


def update_enquiry(db, record_id, payload):
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    db.table("enquiries").update(payload).eq("id", record_id).execute()


def render_dashboard(db):
    st.subheader("Enquiry management dashboard")
    st.caption("Review, update and track enquiries saved in the Bony Polymers cloud database.")

    try:
        records = fetch_enquiries(db)
    except Exception as exc:
        st.error("Could not retrieve enquiries from Supabase.")
        st.caption(f"{type(exc).__name__}: {exc}")
        return

    total = len(records)
    counts = {status: sum(1 for r in records if r.get("status", "Pending") == status)
              for status in STATUSES}

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total enquiries", total)
    c2.metric("Pending", counts["Pending"])
    c3.metric("Under review", counts["Under Review"])
    c4.metric("Completed", counts["Completed"])

    st.divider()
    st.markdown("### Enquiry register")

    search = st.text_input(
        "Search by customer, product or enquiry details",
        placeholder="Type a customer name or product..."
    )
    status_filter = st.selectbox("Filter by status", ["All statuses"] + STATUSES)

    filtered = []
    search_lower = search.strip().lower()
    for record in records:
        current_status = record.get("status") or "Pending"
        searchable = " ".join([
            safe_text(record.get("customer_name")),
            safe_text(record.get("product_category")),
            safe_text(record.get("application")),
            safe_text(record.get("quantity")),
            safe_text(record.get("enquiry_summary")),
        ]).lower()
        if status_filter != "All statuses" and current_status != status_filter:
            continue
        if search_lower and search_lower not in searchable:
            continue
        filtered.append(record)

    st.caption(f"Showing {len(filtered)} of {total} enquiries")

    if not filtered:
        st.info("No enquiries match the selected filters.")
        return

    table_rows = []
    for record in filtered:
        created = record.get("created_at", "")
        if created:
            created = str(created)[:10]
        table_rows.append({
            "Customer": safe_text(record.get("customer_name")),
            "Product": safe_text(record.get("product_category")),
            "Quantity": safe_text(record.get("quantity")),
            "Category": safe_text(record.get("enquiry_category")),
            "Priority": safe_text(record.get("priority_level")),
            "Product category": safe_text(record.get("recommended_product_category")),
            "Assigned manager": safe_text(record.get("assigned_manager_name")),
            "Assignment": safe_text(record.get("assignment_status")),
            "Status": record.get("status") or "Pending",
            "Date received": created or "Not available",
        })
    st.dataframe(table_rows, use_container_width=True, hide_index=True)

    options = {
        f"{safe_text(r.get('customer_name'))} | "
        f"{safe_text(r.get('product_category'))} | "
        f"{str(r.get('id'))[:8]}": r
        for r in filtered
    }
    selected_label = st.selectbox("Select an enquiry to review", list(options.keys()))
    selected = options[selected_label]

    st.divider()
    st.markdown("### Enquiry details")
    st.caption(f"Database record ID: {selected.get('id')}")

    original = selected.get("original_enquiry", "")
    with st.expander("View original customer enquiry"):
        st.text(original or "Original enquiry not available.")

    with st.form("employee_review_form"):
        st.markdown("**Extracted information – edit and verify before saving**")
        edited = {}
        left, right = st.columns(2)

        for index, (key, label) in enumerate(FIELDS):
            with (left if index % 2 == 0 else right):
                current_value = safe_text(selected.get(key))
                if key in ("enquiry_summary", "special_requirements"):
                    edited[key] = st.text_area(
                        label, value=current_value, height=90, key=f"dash_{selected['id']}_{key}"
                    )
                else:
                    edited[key] = st.text_input(
                        label, value=current_value, key=f"dash_{selected['id']}_{key}"
                    )

        st.markdown("**Enquiry handling**")
        current_status = selected.get("status") or "Pending"
        if current_status not in STATUSES:
            current_status = "Pending"
        status = st.selectbox(
            "Enquiry status",
            STATUSES,
            index=STATUSES.index(current_status),
            key=f"status_{selected['id']}",
        )
        assigned_to = st.text_input(
            "Assigned employee / team",
            value=selected.get("assigned_to") or "",
            key=f"assignee_{selected['id']}",
            placeholder="e.g. Sales Team",
        )
        employee_notes = st.text_area(
            "Employee notes",
            value=selected.get("employee_notes") or "",
            key=f"notes_{selected['id']}",
            height=90,
        )

        save_review = st.form_submit_button("Save employee review", type="primary")

    if save_review:
        payload = dict(edited)
        payload.update({
            "status": status,
            "review_status": "Reviewed" if status == "Completed" else status,
            "assigned_to": assigned_to.strip() or None,
            "employee_notes": employee_notes.strip() or None,
        })
        if status == "Completed":
            payload["reviewed_at"] = datetime.now(timezone.utc).isoformat()
        else:
            payload["reviewed_at"] = None

        try:
            update_enquiry(db, selected["id"], payload)
            st.success("Employee changes saved to Supabase.")
            st.rerun()
        except Exception as exc:
            st.error("Could not save the employee review.")
            st.caption(f"{type(exc).__name__}: {exc}")

    st.divider()
    st.markdown("### AI review flags")
    flag_columns = st.columns(2)
    for index, key in enumerate(FLAG_FIELDS):
        with flag_columns[index % 2]:
            st.markdown(f"**{FLAG_LABELS[key]}**")
            values = selected.get(key) or []
            if isinstance(values, str):
                values = [values]
            if values:
                for item in values:
                    st.write(f"• {item}")
            else:
                st.write("None flagged.")

    st.warning(
        "AI does not confirm manufacturing feasibility, select materials, approve "
        "drawings or quality requirements, or prepare quotations."
    )


st.set_page_config(page_title=APP_NAME, page_icon="🏭", layout="wide")

st.markdown("""
<style>
.stApp {background:#f7f9fc}
.block-container {padding-top:1.5rem;max-width:1250px}
.bp-banner {background:#17324d;padding:22px 26px;border-radius:14px;color:white;margin-bottom:18px}
.bp-banner h1 {color:white;margin:0;font-size:1.8rem}
.bp-banner p {color:#d8e4ee;margin:5px 0 0}
</style>
""", unsafe_allow_html=True)

st.markdown(
    '<div class="bp-banner"><h1>BONY POLYMERS</h1>'
    '<p>AI Enquiry Intelligence & Management · Cloud Prototype v3</p></div>',
    unsafe_allow_html=True,
)
st.caption(
    "Academic proof of concept. Use fictional or anonymised enquiries only. "
    "All AI outputs require employee verification."
)

with st.sidebar:
    st.subheader("Prototype controls")
    model = st.text_input("Gemini model", value=DEFAULT_MODEL)
    st.caption("Gemini, Supabase and Make credentials are stored in Streamlit Secrets.")
    st.divider()
    st.markdown("**Human-in-the-loop rule**")
    st.write(
        "AI organises information. Employees and the technical team make "
        "technical and commercial decisions."
    )
    st.divider()
    st.markdown("**Database connection**")
    try:
        supabase = get_supabase_client()
        if supabase:
            st.success("Supabase credentials detected")
        else:
            st.warning("Supabase Secrets not configured")
    except Exception as exc:
        supabase = None
        st.error("Supabase connection setup needs checking.")
        st.caption(f"{type(exc).__name__}: {exc}")

if supabase is None:
    st.error("The application cannot access Supabase. Check SUPABASE_URL and SUPABASE_KEY in Streamlit Secrets.")
    st.stop()

dashboard_tab, new_tab, demo_tab, about_tab = st.tabs(
    ["Enquiry dashboard", "New enquiry", "Demo scenarios", "About"]
)

with dashboard_tab:
    render_dashboard(supabase)

with new_tab:
    st.subheader("Submit a customer enquiry")
    if st.button("Load sample enquiry"):
        st.session_state["bp_enquiry"] = SAMPLE

    enquiry = st.text_area(
        "Paste the customer email or enquiry",
        key="bp_enquiry",
        height=210,
        placeholder="Paste enquiry text here...",
    )

    if st.button("Analyse enquiry", type="primary"):
        if len(enquiry.strip()) < 20:
            st.warning("Please enter a more detailed enquiry.")
        else:
            try:
                api_key = st.secrets.get("GEMINI_API_KEY", "")
                if not api_key:
                    st.error("Gemini API key is not configured. Add GEMINI_API_KEY in Streamlit app Secrets.")
                else:
                    client = genai.Client(api_key=api_key)
                    with st.spinner("Gemini is structuring the enquiry..."):
                        response = client.models.generate_content(
                            model=model.strip(),
                            contents=INSTRUCTIONS + "\n\nCUSTOMER ENQUIRY:\n" + enquiry,
                            config={
                                "response_mime_type": "application/json",
                                "temperature": 0.1,
                            },
                        )
                    result = normalise_result(json.loads(response.text))
                    saved = supabase.table("enquiries").insert(
                        build_database_record(result, enquiry)
                    ).execute()

                    if saved.data:
                        saved_record = saved.data[0]
                        st.session_state["bp_result"] = result
                        st.session_state["bp_original"] = enquiry
                        st.session_state["bp_db_id"] = saved_record["id"]
                        st.success("Analysis complete. Enquiry saved to the cloud database.")

                        # Trigger Make only after Supabase confirms the insert.
                        make_ok, make_detail = send_to_make(saved_record)
                        if make_ok:
                            st.success("Make webhook triggered successfully. The enquiry has been passed to the automation workflow.")
                        else:
                            st.warning("The enquiry is saved in Supabase, but the Make notification could not be sent.")
                            st.caption(make_detail)
                    else:
                        st.error("Analysis completed, but Supabase did not return a saved record. Make was not triggered.")
            except Exception as exc:
                st.error("Analysis or database saving failed.")
                st.caption(f"Technical detail: {type(exc).__name__}: {exc}")

    if "bp_result" in st.session_state:
        result = st.session_state["bp_result"]
        st.divider()
        st.subheader("1. Extracted information")
        st.info("AI-proposed values only. The saved record can be edited from the Enquiry dashboard.")

        left, right = st.columns(2)
        for index, (key, label) in enumerate(FIELDS):
            with (left if index % 2 == 0 else right):
                st.text_input(label, value=safe_text(result.get(key)), disabled=True)

        st.subheader("2. Product-based assignment")
        assigned_category = result.get("recommended_product_category", "Other / Needs Review")
        assigned_manager = MANAGER_DIRECTORY.get(assigned_category)
        st.write(f"**Recommended product category:** {assigned_category}")
        if assigned_manager:
            st.write(f"**Demo manager:** {assigned_manager['name']}")
            st.write(f"**Demo manager email:** {assigned_manager['email']}")
            st.caption("This is a fictional manager identity. Email delivery will use a controlled test inbox configured in Make.")
        else:
            st.warning("This enquiry requires manual category review. No manager has been assigned.")

        st.subheader("3. Review flags")
        columns = st.columns(2)
        for index, key in enumerate(FLAG_FIELDS):
            with columns[index % 2]:
                st.markdown(f"**{FLAG_LABELS[key]}**")
                values = result.get(key) or []
                if values:
                    for item in values:
                        st.write(f"• {item}")
                else:
                    st.write("None flagged.")

        st.info("To edit the extracted information or update its status, open this record in the Enquiry dashboard.")

with demo_tab:
    st.subheader("Suggested test scenarios")
    cases = [
        ("Incomplete enquiry", "Customer asks for 2,000 rubber grommets but provides no drawing, dimensions or material requirement."),
        ("Ambiguous enquiry", "Customer requests a high-quality, heat-resistant rubber component but gives no operating temperature or application details."),
        ("Conflicting enquiry", "The email first states 1,000 pieces per month and later states 1,500 pieces per month."),
        ("Revised requirement", "Customer refers to an earlier enquiry and changes the monthly quantity from 5,000 to 6,000 pieces."),
    ]
    for title, scenario_text in cases:
        with st.expander(title):
            st.write(scenario_text)
            if st.button("Use scenario", key="case_" + title):
                st.session_state["bp_enquiry"] = scenario_text
                st.info("Scenario loaded. Return to New enquiry and analyse it.")

with about_tab:
    st.subheader("Prototype scope")
    st.markdown("""
**Included:** Gemini enquiry extraction, missing-information and ambiguity flags,
conflict detection, clarification questions, AI-suggested enquiry category, priority
and product category, product-specific demo manager assignment, Supabase persistence,
enquiry register, employee editing, assignment field and persistent status management.

**Not yet included:** Live employee contacts, production-grade identity/access controls,
CRM integration or engineering drawing interpretation. Product-category assignments
currently use fictional demo manager identities. New saved enquiries are sent to the
connected Make webhook, which can trigger the configured email notification scenario.

This is an academic proof of concept. Employees must verify AI-proposed information.
""")
    st.info("Use fictional or anonymised data. This is not a production system.")
