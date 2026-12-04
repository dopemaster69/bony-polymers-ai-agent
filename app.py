import json
import streamlit as st
from google import genai

APP_NAME = "Bony Polymers | Enquiry Intelligence"
DEFAULT_MODEL = "gemini-3.8-flash"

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
LIST_FIELDS = ["missing_information", "ambiguities", "conflicting_information", "clarification_questions"]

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

st.set_page_config(page_title=APP_NAME, page_icon="🏭", layout="wide")

if "bp_analysis_id" not in st.session_state:
    st.session_state["bp_analysis_id"] = 0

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
    '<p>AI Enquiry Structuring & Gap-Flagging Assistant · Cloud Prototype v1</p></div>',
    unsafe_allow_html=True,
)
st.caption("Academic proof of concept. Use fictional or anonymised enquiries only. All AI outputs require employee verification.")

with st.sidebar:
    st.subheader("Prototype controls")
    model = st.text_input("Gemini model", value=DEFAULT_MODEL)
    st.caption("The API key is stored in Streamlit Secrets, not in this code repository.")
    st.divider()
    st.markdown("**Human-in-the-loop rule**")
    st.write("AI organises information. Employees and the technical team make technical and commercial decisions.")

new_tab, demo_tab, about_tab = st.tabs(["New enquiry", "Demo scenarios", "About"])

with new_tab:
    st.subheader("Submit a customer enquiry")

    if st.button("Load sample enquiry"):
        st.session_state["bp_enquiry"] = SAMPLE
        st.session_state.pop("bp_result", None)
        st.session_state.pop("bp_original", None)
        st.session_state.pop("bp_reviewed", None)

    enquiry = st.text_area(
        "Paste the customer email or enquiry",
        key="bp_enquiry",
        height=210,
        placeholder="Paste enquiry text here...",
    )

    if st.button("Analyse enquiry", type="primary"):
        # Clear previous results so a failed new request cannot display stale output.
        st.session_state.pop("bp_result", None)
        st.session_state.pop("bp_original", None)
        st.session_state.pop("bp_reviewed", None)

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
                            config={"response_mime_type": "application/json", "temperature": 0.1},
                        )

                    if not response.text:
                        raise ValueError("Gemini returned an empty response.")

                    result = json.loads(response.text)

                    for key, _ in FIELDS:
                        value = result.get(key, "Not provided")
                        result[key] = "Not provided" if value is None else str(value)

                    for key in LIST_FIELDS:
                        value = result.get(key, [])
                        if value is None:
                            value = []
                        elif not isinstance(value, list):
                            value = [str(value)]
                        result[key] = [str(item) for item in value]

                    # Incrementing the ID creates fresh widget keys for every analysis.
                    # This prevents Streamlit from reusing text_input/text_area values
                    # left over from the previous enquiry.
                    st.session_state["bp_analysis_id"] += 1
                    st.session_state["bp_result"] = result
                    st.session_state["bp_original"] = enquiry
                    st.success("Analysis complete. Review the proposed extraction.")

            except json.JSONDecodeError:
                st.error("Gemini returned a response that could not be read as JSON. Please try again.")
            except Exception as exc:
                st.error("Analysis failed. Check the API key, model name, quota and app logs.")
                st.caption(f"Technical detail: {type(exc).__name__}: {exc}")

    if "bp_result" in st.session_state:
        result = st.session_state["bp_result"]
        analysis_id = st.session_state["bp_analysis_id"]

        st.divider()
        st.subheader("1. Extracted information")
        st.info("AI-proposed values only. Edit and verify them against the original enquiry.")

        edited = {}
        left, right = st.columns(2)

        for i, (key, label) in enumerate(FIELDS):
            value = str(result.get(key, "Not provided"))
            widget_key = f"edit_{analysis_id}_{key}"
            with (left if i % 2 == 0 else right):
                if key in ("enquiry_summary", "special_requirements"):
                    edited[key] = st.text_area(label, value, key=widget_key, height=90)
                else:
                    edited[key] = st.text_input(label, value, key=widget_key)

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

        st.warning("AI does not confirm manufacturing feasibility, select materials, approve drawings or quality requirements, or prepare quotations.")

        if st.button("Confirm employee review (demo only)", type="primary"):
            st.session_state["bp_reviewed"] = {
                "fields": edited,
                "status": "Employee reviewed (session only)",
                "original_enquiry": st.session_state.get("bp_original", ""),
            }
            st.success("Review marked complete for this browser session. Persistent database storage comes in the next phase.")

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
    for title, text in cases:
        with st.expander(title):
            st.write(text)
            if st.button("Use scenario", key="case_" + title):
                st.session_state["bp_enquiry"] = text
                st.session_state.pop("bp_result", None)
                st.session_state.pop("bp_original", None)
                st.session_state.pop("bp_reviewed", None)
                st.info("Scenario loaded. Return to New enquiry and analyse it.")

with about_tab:
    st.subheader("Prototype scope")
    st.markdown("""
**Included:** browser interface, Gemini extraction, missing-information and ambiguity
flags, conflict detection, clarification questions, editable employee review and test cases.

**Not yet included:** persistent cloud database, user login, automated assignment,
notifications, reminders, CRM integration or engineering drawing interpretation.

This version keeps reviewed data in browser session state only. It is not a permanent
enquiry register. Supabase and Make will be added in later phases.
""")
    st.info("Use fictional or anonymised data. This is an academic proof of concept, not a production system.")
