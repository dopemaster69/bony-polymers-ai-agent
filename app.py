import json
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
]

FLAG_FIELDS = [
    "missing_information",
    "ambiguities",
    "conflicting_information",
    "clarification_questions",
]

INSTRUCTIONS = """
You are an enquiry-structuring assistant for Bony Polymers, a B2B manufacturer.
Organise only information explicitly stated in the customer enquiry.
Never decide manufacturing feasibility, select materials, approve specifications,
estimate prices or lead times, or invent missing details.

Return one JSON object with exactly these keys:
customer_name, customer_contact, product_category, application, dimensions,
material_requirement, quantity, drawing_or_specification, quality_requirements,
performance_expectations, special_requirements, enquiry_summary,
missing_information, ambiguities, conflicting_information, clarification_questions.

For scalar fields not explicitly present, use "Not provided".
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
    """Create a server-side Supabase client using Streamlit Secrets."""
    url = st.secrets.get("SUPABASE_URL", "")
    key = st.secrets.get("SUPABASE_KEY", "")
    if not url or not key:
        return None
    return create_client(url, key)

def normalise_result(result):
    for key, _ in FIELDS:
        result.setdefault(key, "Not provided")
    for key in FLAG_FIELDS:
        result.setdefault(key, [])
        if not isinstance(result[key], list):
            result[key] = [str(result[key])]
    return result

def build_database_record(result, original_enquiry):
    record = {key: result.get(key, "Not provided") for key, _ in FIELDS}
    record["original_enquiry"] = original_enquiry
    for key in FLAG_FIELDS:
        record[key] = result.get(key, [])
    record["review_status"] = "Pending"
    return record

st.set_page_config(page_title=APP_NAME, page_icon="🏭", layout="wide")
st.markdown("""
<style>
.stApp {background:#f7f9fc}
.block-container {padding-top:1.5rem;max-width:1150px}
.bp-banner {background:#17324d;padding:22px 26px;border-radius:14px;color:white;margin-bottom:18px}
.bp-banner h1 {color:white;margin:0;font-size:1.8rem}
.bp-banner p {color:#d8e4ee;margin:5px 0 0}
</style>
""", unsafe_allow_html=True)
st.markdown(
    '<div class="bp-banner"><h1>BONY POLYMERS</h1>'
    '<p>AI Enquiry Structuring & Gap-Flagging Assistant · Cloud Prototype v2</p></div>',
    unsafe_allow_html=True,
)
st.caption(
    "Academic proof of concept. Use fictional or anonymised enquiries only. "
    "All AI outputs require employee verification."
)

with st.sidebar:
    st.subheader("Prototype controls")
    model = st.text_input("Gemini model", value=DEFAULT_MODEL)
    st.caption("Gemini and Supabase credentials are stored in Streamlit Secrets.")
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

new_tab, demo_tab, about_tab = st.tabs(["New enquiry", "Demo scenarios", "About"])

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
                    st.session_state["bp_result"] = result
                    st.session_state["bp_original"] = enquiry
                    st.session_state.pop("bp_reviewed", None)
                    st.session_state.pop("bp_db_id", None)

                    # Save the original enquiry and AI extraction as a pending record.
                    try:
                        db = get_supabase_client()
                        if db:
                            saved = db.table("enquiries").insert(
                                build_database_record(result, enquiry)
                            ).execute()
                            if saved.data:
                                st.session_state["bp_db_id"] = saved.data[0]["id"]
                                st.success("Analysis complete. Enquiry saved to the cloud database.")
                            else:
                                st.warning("Analysis complete, but the database did not return a saved record ID.")
                        else:
                            st.warning("Analysis complete. Supabase credentials are not configured, so this enquiry was not saved.")
                    except Exception as db_exc:
                        st.warning("Analysis complete, but saving to Supabase failed. The AI result is still available below.")
                        st.caption(f"Database detail: {type(db_exc).__name__}: {db_exc}")
            except Exception as exc:
                st.error("Analysis failed. Check the Gemini API key, model name, quota and app logs.")
                st.caption(f"Technical detail: {type(exc).__name__}: {exc}")

    if "bp_result" in st.session_state:
        result = st.session_state["bp_result"]
        st.divider()
        st.subheader("1. Extracted information")
        st.info("AI-proposed values only. Edit and verify them against the original enquiry.")
        edited = {}
        left, right = st.columns(2)
        for i, (key, label) in enumerate(FIELDS):
            with (left if i % 2 == 0 else right):
                value = str(result.get(key, "Not provided"))
                if key in ("enquiry_summary", "special_requirements"):
                    edited[key] = st.text_area(label, value, key="edit_" + key, height=90)
                else:
                    edited[key] = st.text_input(label, value, key="edit_" + key)

        st.subheader("2. Review flags")
        c1, c2 = st.columns(2)
        groups = [
            ("Potentially missing information", "missing_information"),
            ("Ambiguities", "ambiguities"),
            ("Conflicting information", "conflicting_information"),
            ("Suggested clarification questions", "clarification_questions"),
        ]
        for i, (label, key) in enumerate(groups):
            with (c1 if i % 2 == 0 else c2):
                st.markdown("**" + label + "**")
                if result[key]:
                    for item in result[key]:
                        st.write("• " + str(item))
                else:
                    st.write("None flagged.")

        st.warning(
            "AI does not confirm manufacturing feasibility, select materials, "
            "approve drawings or quality requirements, or prepare quotations."
        )

        if st.button("Confirm employee review", type="primary"):
            reviewed_record = {
                "fields": edited,
                "status": "Employee reviewed",
                "original_enquiry": st.session_state.get("bp_original", ""),
            }
            try:
                db = get_supabase_client()
                db_id = st.session_state.get("bp_db_id")
                if db and db_id:
                    update_payload = dict(edited)
                    update_payload["review_status"] = "Reviewed"
                    update_payload["reviewed_fields"] = edited
                    update_payload["reviewed_at"] = "now()"
                    # Use a server timestamp generated by PostgreSQL.
                    from datetime import datetime, timezone
                    update_payload["reviewed_at"] = datetime.now(timezone.utc).isoformat()
                    db.table("enquiries").update(update_payload).eq("id", db_id).execute()
                    st.session_state["bp_reviewed"] = reviewed_record
                    st.success("Employee review saved to Supabase.")
                elif db:
                    st.error("No database record ID was found for this enquiry. Analyse it again, then confirm review.")
                else:
                    st.error("Supabase is not configured. The review could not be saved.")
            except Exception as db_exc:
                st.error("The review could not be saved to Supabase.")
                st.caption(f"Database detail: {type(db_exc).__name__}: {db_exc}")

        if st.session_state.get("bp_reviewed"):
            with st.expander("View reviewed record"):
                st.json(st.session_state["bp_reviewed"])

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
**Included:** browser interface, Gemini extraction, missing-information and ambiguity
flags, conflict detection, clarification questions, editable employee review,
Supabase persistence and test cases.

**Not yet included:** user login, automated assignment, notifications, reminders,
CRM integration or engineering drawing interpretation.

Enquiries are saved with a Pending status after AI analysis. Employee-reviewed
fields and the Reviewed status are saved when an employee confirms the review.
""")
    st.info(
        "Use fictional or anonymised data. This is an academic proof of concept, "
        "not a production system."
    )
