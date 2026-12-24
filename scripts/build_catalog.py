"""Author the live scheme catalogue.

Each entry was written from the official sources it lists. The numbered clauses are our own plain-language
summaries (the interface labels them that way and links to the source); every rule condition quotes one of them, and
a quote that does not occur verbatim stops the build.

`checked` on a source says how it was read: "full" means the page itself was opened, "extract" means the text was read
through a search index because the site did not answer from the build environment. Entries that rest only on extracts
are marked for a human check in the application.

Run:  python scripts/build_catalog.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from schemesetu.catalog import guideline_markdown  # noqa: E402
from schemesetu.corpus import parse_guideline  # noqa: E402
from schemesetu.dsl import SchemeRules  # noqa: E402

OUT = ROOT / "data" / "catalog"
CHECKED_ON = "2026-12-24"
PIB = "Press Information Bureau, Government of India"
AIR = "All India Radio News (Prasar Bharati)"


def pib(prid: int, title: str, on: str) -> dict:
    url = f"https://www.pib.gov.in/PressReleasePage.aspx?PRID={prid}"
    return {"title": title, "url": url, "publisher": PIB, "published_on": on, "checked": "full"}


def src(title: str, url: str, publisher: str, on: str | None = None) -> dict:
    return {"title": title, "url": url, "publisher": publisher, "published_on": on, "checked": "extract"}


def C(field, op, value, section, quote):  # noqa: N802
    return {
        "type": "condition",
        "field": field,
        "op": op,
        "value": value,
        "citation": {"section": section, "quote": quote},
    }


def ALL(*c):  # noqa: N802
    return {"type": "all", "children": list(c)}


def ANY(*c):  # noqa: N802
    return {"type": "any", "children": list(c)}


def NOT(c):  # noqa: N802
    return {"type": "not", "child": c}


def WB(section="3.1", quote="must be a resident of West Bengal"):  # noqa: N802
    return C("state", "eq", "west_bengal", section, quote)


SCHEMES: dict[str, dict] = {}


def scheme(sid: str, **kw) -> None:
    SCHEMES[sid] = {"scheme_id": sid, **kw}


NSAP = pib(
    2323264,
    "Cabinet approves continuation of the National Social Assistance Programme, 2026-27 to 2030-31",
    "2026-10-14",
)

# ---- central schemes -------------------------------------------------------------------------------------
scheme(
    "pm_kisan",
    name="PM-KISAN: Pradhan Mantri Kisan Samman Nidhi",
    department="Ministry of Agriculture and Farmers Welfare",
    categories=["agriculture", "financial"],
    summary="Rs 6,000 a year, in three instalments, for farmer families that own cultivable land.",
    benefits=["Rs 6,000 per year, paid in three equal instalments of Rs 2,000 directly into the bank account."],
    eligibility=["The family must own cultivable land recorded in its name in State land records."],
    exclusions=[
        "Families in which any member paid income tax in the last assessment year are not eligible.",
        "Families of serving or retired government employees are not eligible.",
    ],
    rule=ALL(
        C("land_holding_hectares", "gt", 0, "3.1", "must own cultivable land"),
        NOT(
            C(
                "is_income_taxpayer",
                "eq",
                True,
                "4.1",
                "any member paid income tax in the last assessment year are not eligible",
            )
        ),
        NOT(C("is_govt_employee", "eq", True, "4.2", "serving or retired government employees are not eligible")),
    ),
    cautions=[
        "Class IV, Group D and multi-tasking government staff are exempt from the government-employee exclusion.",
        "Pensioners receiving Rs 10,000 or more a month, institutional landholders and registered professionals are also excluded.",
    ],
    documents=["aadhaar", "land_record", "bank_passbook"],
    steps=[
        "Register on the PM-KISAN portal, or at a Common Service Centre.",
        "Complete e-KYC.",
        "Link the bank account to Aadhaar so instalments can be paid.",
    ],
    portal="https://pmkisan.gov.in/",
    apply_url="https://pmkisan.gov.in/",
    sources=[
        pib(2292437, "Cabinet approves continuation of the PM-KISAN Scheme from 2026-27 to 2030-31", "2026-07-31"),
        src(
            "PM-KISAN: frequently asked questions", "https://pmkisan.gov.in/Documents/FAQPMKISAN.pdf", "PM-KISAN portal"
        ),
    ],
    aliases=["PM-KISAN", "PM Kisan", "Kisan Samman Nidhi", "पीएम किसान", "किसान सम्मान निधि", "পিএম কিষাণ"],
)
scheme(
    "pm_jay",
    name="AB PM-JAY: Ayushman Bharat Pradhan Mantri Jan Arogya Yojana",
    department="Ministry of Health and Family Welfare (National Health Authority)",
    categories=["health"],
    summary="Hospital cover of up to Rs 5 lakh a year for eligible families, and for everyone aged 70 or above.",
    benefits=["Cashless hospital cover of up to Rs 5 lakh per family per year for secondary and tertiary care."],
    eligibility=[
        "Families on the deprivation or poverty (BPL) list used by the scheme are eligible.",
        "All citizens aged 70 years and above are eligible, whatever their income.",
    ],
    exclusions=[],
    rule=ANY(
        C("is_bpl", "eq", True, "3.1", "Families on the deprivation or poverty (BPL) list"),
        C("age", "gte", 70, "3.2", "All citizens aged 70 years and above are eligible"),
    ),
    cautions=[
        "Families are identified from official lists, so a BPL card alone does not guarantee inclusion.",
        "In West Bengal, existing Swasthya Sathi members are being moved into this scheme.",
    ],
    documents=["aadhaar", "ration_card"],
    steps=[
        "Ask at an empanelled hospital or a Common Service Centre to check your family's entitlement.",
        "Complete Aadhaar e-KYC to receive an Ayushman card.",
        "Show the card at any empanelled hospital in India.",
    ],
    portal=None,
    apply_url=None,
    sources=[
        pib(2353019, "Update on Ayushman Bharat - Pradhan Mantri Jan Arogya Yojana", "2026-12-22"),
        pib(2270375, "West Bengal becomes 36th State/UT to implement Ayushman Bharat PM-JAY", "2026-06-08"),
    ],
    aliases=["PM-JAY", "PMJAY", "Ayushman Bharat", "Ayushman card", "आयुष्मान", "আয়ুষ্মান", "ஆயுஷ்மான்", "ఆయుష్మాన్"],
)
scheme(
    "pmay_g",
    name="PMAY-G: Pradhan Mantri Awaas Yojana - Gramin",
    department="Ministry of Rural Development",
    categories=["housing"],
    summary="Help to build a pucca house for rural families living in kutcha houses.",
    benefits=[
        "Assistance of Rs 1.20 lakh in plain areas and Rs 1.30 lakh in hilly and difficult areas to build a pucca house."
    ],
    eligibility=["The household must live in a rural area."],
    exclusions=[
        "Households that already live in a pucca house are not eligible.",
        "Households with any member paying income tax are excluded.",
        "Households with any member who is a government employee are excluded.",
        "Households owning 5 acres (about 2.02 hectares) or more of land are excluded; for irrigated land the limit is 2.5 acres.",
    ],
    rule=ALL(
        C("residence", "eq", "rural", "3.1", "The household must live in a rural area"),
        NOT(C("has_pucca_house", "eq", True, "4.1", "already live in a pucca house are not eligible")),
        NOT(C("is_income_taxpayer", "eq", True, "4.2", "any member paying income tax are excluded")),
        NOT(C("is_govt_employee", "eq", True, "4.3", "any member who is a government employee are excluded")),
        NOT(
            C(
                "land_holding_hectares",
                "gte",
                2.02,
                "4.4",
                "owning 5 acres (about 2.02 hectares) or more of land are excluded",
            )
        ),
    ),
    cautions=[
        "Other automatic exclusions apply: a member earning over Rs 15,000 a month, a motorised three or four wheeler, a Kisan Credit Card limit of Rs 50,000 or more, professional tax, or a registered non-farm business.",
        "Selection is made from the Awaas+ survey list verified by the Gram Sabha.",
    ],
    documents=["aadhaar", "bank_passbook", "job_card"],
    steps=[
        "Ask the Gram Panchayat whether your household is on the Awaas+ list.",
        "The list is verified by the Gram Sabha.",
        "Approved families receive assistance in instalments as the house is built.",
    ],
    portal="https://pmayg.dord.gov.in/",
    apply_url=None,
    sources=[pib(2080091, "Automatic exclusion criteria for PMAY-Gramin beneficiaries", "2024-12-03")],
    aliases=["PMAY-G", "PMAY Gramin", "Awaas Yojana Gramin", "Gramin Awaas", "ग्रामीण आवास", "আবাস যোজনা গ্রামীণ"],
)
scheme(
    "pmay_u",
    name="PMAY-U 2.0: Pradhan Mantri Awas Yojana - Urban",
    department="Ministry of Housing and Urban Affairs",
    categories=["housing"],
    summary="Support for urban families earning up to Rs 9 lakh a year to build, buy or rent a home.",
    benefits=[
        "Central assistance or interest subsidy to build, buy or rent an affordable home, depending on the income group."
    ],
    eligibility=[
        "The family must live in an urban area.",
        "Annual household income must not exceed Rs 9 lakh (EWS up to Rs 3 lakh, LIG up to Rs 6 lakh, MIG up to Rs 9 lakh).",
    ],
    exclusions=["Families who own a pucca house anywhere in India, in any member's name, are not eligible."],
    rule=ALL(
        C("residence", "eq", "urban", "3.1", "The family must live in an urban area"),
        C("annual_income", "lte", 900000, "3.2", "Annual household income must not exceed Rs 9 lakh"),
        NOT(C("has_pucca_house", "eq", True, "4.1", "own a pucca house anywhere in India")),
    ),
    cautions=["Which form of support applies depends on your income group and on projects open in your town."],
    documents=["aadhaar", "income_certificate", "bank_passbook", "no_house_declaration"],
    steps=[
        "Check which vertical fits you: own construction, affordable housing in partnership, rental housing or interest subsidy.",
        "Apply on the PMAY-U portal or at your urban local body.",
        "Keep the application number to track progress.",
    ],
    portal="https://pmay-urban.gov.in/",
    apply_url="https://pmay-urban.gov.in/",
    sources=[
        src(
            "PMAY-U: The Story of Housing, Inclusion and Empowerment",
            "https://static.pib.gov.in/WriteReadData/specificdocs/documents/2026/sep/doc_9883_20260916_13045001.pdf",
            PIB,
            "2026-09-16",
        ),
        {
            "title": "PMAY-U portal",
            "url": "https://pmay-urban.gov.in/",
            "publisher": "Ministry of Housing and Urban Affairs",
            "published_on": None,
            "checked": "full",
        },
    ],
    aliases=["PMAY-U", "PMAY Urban", "Awas Yojana Urban", "शहरी आवास", "আবাস যোজনা শহর"],
)
scheme(
    "pm_ujjwala",
    name="PMUY: Pradhan Mantri Ujjwala Yojana",
    department="Ministry of Petroleum and Natural Gas",
    categories=["energy", "women"],
    summary="A deposit-free LPG connection for adult women from poor households without one.",
    benefits=["A deposit-free LPG connection with the cylinder, regulator and hose."],
    eligibility=[
        "The applicant must be a woman.",
        "The applicant must be 18 years of age or above.",
        "The household must be poor (on the BPL or deprivation list), or belong to a Scheduled Caste or Scheduled Tribe.",
    ],
    exclusions=["There must be no existing LPG connection in the name of any family member."],
    rule=ALL(
        C("gender", "eq", "female", "3.1", "The applicant must be a woman"),
        C("age", "gte", 18, "3.2", "The applicant must be 18 years of age or above"),
        ANY(
            C("is_bpl", "eq", True, "3.3", "The household must be poor (on the BPL or deprivation list)"),
            C("social_category", "in", ["sc", "st"], "3.3", "belong to a Scheduled Caste or Scheduled Tribe"),
        ),
        NOT(C("has_lpg_connection", "eq", True, "4.1", "no existing LPG connection in the name of any family member")),
    ),
    cautions=[
        "Other groups also qualify, including PMAY-Gramin and Antyodaya beneficiaries, forest dwellers, tea-garden workers and other poor households who sign the 14-point declaration."
    ],
    documents=["aadhaar", "ration_card", "address_proof", "bank_passbook"],
    steps=[
        "Fill in the KYC form at an LPG distributor or through the PMUY portal.",
        "Migrant families may give a self-declaration instead of address proof and ration card.",
        "The distributor checks for an existing connection, then installs the new one.",
    ],
    portal="https://www.pmuy.gov.in/",
    apply_url="https://www.pmuy.gov.in/ujjwala2.html",
    sources=[
        pib(2082375, "Distribution of LPG connections to eligible beneficiaries", "2024-12-09"),
        src(
            "New Ujjwala 2.0 connection",
            "https://www.pmuy.gov.in/ujjwala2.html",
            "Ministry of Petroleum and Natural Gas",
        ),
    ],
    aliases=["PMUY", "Ujjwala", "उज्ज्वला", "উজ্জ্বলা", "உஜ்வாலா", "ఉజ్వల"],
)
scheme(
    "sukanya_samriddhi",
    name="SSY: Sukanya Samriddhi Yojana",
    department="Ministry of Finance",
    categories=["savings", "women"],
    summary="A high-interest savings account for a girl child, opened before she turns 10.",
    benefits=[
        "A small-savings account with a notified interest rate; deposits from Rs 250 to Rs 1.5 lakh in a financial year."
    ],
    eligibility=["The account is opened by a parent or legal guardian for a girl child below 10 years of age."],
    exclusions=[],
    rule=C("has_girl_child_under_10", "eq", True, "3.1", "a girl child below 10 years of age"),
    cautions=[
        "A family can hold two accounts, one for each of two girls; there is an exception for twins or triplets."
    ],
    documents=["birth_certificate_child", "aadhaar", "address_proof", "photo"],
    steps=[
        "Visit a post office or an authorised bank with the girl's birth certificate.",
        "Fill in the account opening form.",
        "Deposit at least Rs 250 to open the account.",
    ],
    portal="https://www.indiapost.gov.in/",
    apply_url=None,
    sources=[
        src(
            "Investing in Her Future: Sukanya Samriddhi Yojana",
            "https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/jan/doc2025121487401.pdf",
            PIB,
            "2025-01-21",
        )
    ],
    aliases=["Sukanya", "Sukanya Samriddhi", "सुकन्या", "সুকন্যা", "சுகன்யா", "సుకన్య"],
)
scheme(
    "atal_pension",
    name="APY: Atal Pension Yojana",
    department="Ministry of Finance (PFRDA)",
    categories=["pension", "financial"],
    summary="A guaranteed pension of Rs 1,000 to Rs 5,000 a month from age 60, in return for small contributions.",
    benefits=[
        "A guaranteed minimum pension of Rs 1,000 to Rs 5,000 per month from the age of 60, depending on contributions."
    ],
    eligibility=[
        "Any citizen between 18 and 40 years of age can join.",
        "The subscriber must have a savings account with a bank or post office.",
    ],
    exclusions=["Anyone who is or has been an income tax payer cannot join, with effect from 1 October 2022."],
    rule=ALL(
        C("age", "gte", 18, "3.1", "between 18 and 40 years of age"),
        C("age", "lte", 40, "3.1", "between 18 and 40 years of age"),
        C("has_bank_account", "eq", True, "3.2", "must have a savings account with a bank or post office"),
        NOT(C("is_income_taxpayer", "eq", True, "4.1", "is or has been an income tax payer cannot join")),
    ),
    cautions=[
        "The exclusion covers people who paid income tax in the past, not only last year.",
        "You can join until the day before your 40th birthday.",
    ],
    documents=["aadhaar", "bank_passbook", "mobile_number"],
    steps=[
        "Ask your bank or post office for the APY registration form, or use its net banking.",
        "Choose the pension amount.",
        "Contributions are debited automatically.",
    ],
    portal="https://npstrust.org.in/",
    apply_url=None,
    sources=[
        src(
            "Atal Pension Yojana: Securing Retirement for India's Unorganised Sector",
            "https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/may/doc202558551701.pdf",
            PIB,
            "2025-05-08",
        ),
        src(
            "Frequently Asked Questions - Atal Pension Yojana",
            "https://npstrust.org.in/sites/default/files/inline-images/01-APY_FAQ.pdf",
            "NPS Trust",
        ),
    ],
    aliases=["APY", "Atal Pension", "अटल पेंशन", "অটল পেনশন", "அடல் பென்ஷன்", "అటల్ పెన్షన్"],
)
scheme(
    "pmjjby",
    name="PMJJBY: Pradhan Mantri Jeevan Jyoti Bima Yojana",
    department="Ministry of Finance",
    categories=["insurance"],
    summary="Rs 2 lakh of life cover for Rs 436 a year.",
    benefits=["Rs 2 lakh is paid to the family on death from any cause, for a premium of Rs 436 a year."],
    eligibility=[
        "Persons aged 18 to 50 years can join.",
        "The person must have a savings account with a bank or post office.",
    ],
    exclusions=[],
    rule=ALL(
        C("age", "gte", 18, "3.1", "Persons aged 18 to 50 years can join"),
        C("age", "lte", 50, "3.1", "Persons aged 18 to 50 years can join"),
        C("has_bank_account", "eq", True, "3.2", "must have a savings account with a bank or post office"),
    ),
    cautions=["People who join before 50 can keep the cover until 55 by paying the premium."],
    documents=["aadhaar", "bank_passbook"],
    steps=[
        "Fill in the consent form at your bank or post office, or use net banking.",
        "The premium is debited once a year.",
    ],
    portal="https://www.jansuraksha.gov.in/",
    apply_url=None,
    sources=[
        src(
            "Pradhan Mantri Jeevan Jyoti Bima Yojana",
            "https://financialservices.gov.in/pradhan-mantri-jeevan-jyoti-bima-yojana-pmjjby",
            "Department of Financial Services",
        )
    ],
    aliases=["PMJJBY", "Jeevan Jyoti", "जीवन ज्योति", "জীবন জ্যোতি"],
)
scheme(
    "pmsby",
    name="PMSBY: Pradhan Mantri Suraksha Bima Yojana",
    department="Ministry of Finance",
    categories=["insurance"],
    summary="Rs 2 lakh of accident cover for Rs 20 a year.",
    benefits=[
        "Rs 2 lakh for accidental death or total disability and Rs 1 lakh for partial disability, for Rs 20 a year."
    ],
    eligibility=[
        "Persons aged 18 to 70 years can join.",
        "The person must have a savings account with a bank or post office.",
    ],
    exclusions=[],
    rule=ALL(
        C("age", "gte", 18, "3.1", "Persons aged 18 to 70 years can join"),
        C("age", "lte", 70, "3.1", "Persons aged 18 to 70 years can join"),
        C("has_bank_account", "eq", True, "3.2", "must have a savings account with a bank or post office"),
    ),
    cautions=[],
    documents=["aadhaar", "bank_passbook"],
    steps=[
        "Fill in the consent form at your bank or post office, or use net banking.",
        "The premium is debited once a year.",
    ],
    portal="https://www.jansuraksha.gov.in/",
    apply_url=None,
    sources=[
        src(
            "Pradhan Mantri Suraksha Bima Yojana",
            "https://financialservices.gov.in/pmsby",
            "Department of Financial Services",
        )
    ],
    aliases=["PMSBY", "Suraksha Bima", "सुरक्षा बीमा", "সুরক্ষা বিমা"],
)
scheme(
    "pm_sym",
    name="PM-SYM: Pradhan Mantri Shram Yogi Maan-dhan",
    department="Ministry of Labour and Employment",
    categories=["pension", "employment"],
    summary="A Rs 3,000 monthly pension after 60 for unorganised workers, with matching contributions.",
    benefits=[
        "An assured pension of Rs 3,000 per month after the age of 60. The government matches your contribution of Rs 55 to Rs 200 a month."
    ],
    eligibility=[
        "The applicant must be an unorganised worker, for example a street vendor, domestic worker, construction worker or farm labourer.",
        "The age at joining must be between 18 and 40 years.",
        "Monthly income must be Rs 15,000 or less.",
    ],
    exclusions=["Members of EPFO, ESIC or NPS are not eligible.", "Income tax payers are not eligible."],
    rule=ALL(
        C(
            "occupation",
            "in",
            ["unorganised_worker", "street_vendor"],
            "3.1",
            "must be an unorganised worker, for example a street vendor",
        ),
        C("age", "gte", 18, "3.2", "between 18 and 40 years"),
        C("age", "lte", 40, "3.2", "between 18 and 40 years"),
        C("monthly_income", "lte", 15000, "3.3", "Monthly income must be Rs 15,000 or less"),
        NOT(C("is_epfo_member", "eq", True, "4.1", "Members of EPFO, ESIC or NPS are not eligible")),
        NOT(C("is_income_taxpayer", "eq", True, "4.2", "Income tax payers are not eligible")),
    ),
    cautions=[
        "The limit applies to your own income; we use household income, so check if several people in the house earn."
    ],
    documents=["aadhaar", "bank_passbook", "mobile_number"],
    steps=[
        "Visit a Common Service Centre with Aadhaar and your savings account, or enrol yourself on the Maandhan portal.",
        "Pay the first contribution.",
        "Later contributions are debited automatically.",
    ],
    portal="https://maandhan.in/",
    apply_url="https://maandhan.in/",
    sources=[pib(2293891, "Over 54 lakh beneficiaries enrolled under PM-SYM across the country", "2026-08-03")],
    aliases=["PM-SYM", "Shram Yogi", "Maandhan", "Maan-dhan", "श्रम योगी", "শ্রমযোগী"],
)
scheme(
    "ignoaps",
    name="PM Vridhavastha Pension: old age pension (earlier IGNOAPS)",
    department="Ministry of Rural Development (National Social Assistance Programme)",
    categories=["pension"],
    summary="A monthly pension for people aged 60 or above from families below the poverty line.",
    benefits=[
        "Central assistance of Rs 200 per month from 60 to 79 years and Rs 500 per month from 80 years. States add their own top-up."
    ],
    eligibility=[
        "The applicant must be 60 years of age or above.",
        "The applicant must belong to a household below the poverty line (BPL).",
    ],
    exclusions=[],
    rule=ALL(
        C("age", "gte", 60, "3.1", "must be 60 years of age or above"),
        C("is_bpl", "eq", True, "3.2", "must belong to a household below the poverty line (BPL)"),
    ),
    cautions=[
        "The amount you receive depends on your State's top-up. West Bengal announced Rs 1,500 a month in total from August 2026."
    ],
    documents=["age_proof", "ration_card", "aadhaar", "bank_passbook"],
    steps=[
        "Apply to the Gram Panchayat or municipality, or through the UMANG app.",
        "The application is verified locally.",
        "The pension is paid into your bank or post office account.",
    ],
    portal="https://nsap.nic.in/",
    apply_url="https://web.umang.gov.in/",
    sources=[NSAP],
    aliases=[
        "IGNOAPS",
        "old age pension",
        "Vridhavastha Pension",
        "वृद्धावस्था पेंशन",
        "বার্ধক্য ভাতা",
        "முதியோர் ஓய்வூதியம்",
        "వృద్ధాప్య పెన్షన్",
    ],
)
scheme(
    "ignwps",
    name="PM Vidhawa Pension: widow pension (earlier IGNWPS)",
    department="Ministry of Rural Development (National Social Assistance Programme)",
    categories=["pension", "women"],
    summary="A monthly pension for widows aged 40 to 79 from families below the poverty line.",
    benefits=["Central assistance of Rs 300 per month, plus any State top-up."],
    eligibility=[
        "The applicant must be a widow.",
        "The applicant must be aged between 40 and 79 years.",
        "The applicant must belong to a household below the poverty line (BPL).",
    ],
    exclusions=[],
    rule=ALL(
        C("gender", "eq", "female", "3.1", "The applicant must be a widow"),
        C("marital_status", "eq", "widowed", "3.1", "The applicant must be a widow"),
        C("age", "gte", 40, "3.2", "aged between 40 and 79 years"),
        C("age", "lte", 79, "3.2", "aged between 40 and 79 years"),
        C("is_bpl", "eq", True, "3.3", "must belong to a household below the poverty line (BPL)"),
    ),
    cautions=["From the age of 80 the old age pension applies instead."],
    documents=["death_certificate_spouse", "age_proof", "ration_card", "aadhaar", "bank_passbook"],
    steps=[
        "Apply to the Gram Panchayat or municipality with your husband's death certificate, or through the UMANG app.",
        "The application is verified locally.",
        "The pension is paid into your bank or post office account.",
    ],
    portal="https://nsap.nic.in/",
    apply_url="https://web.umang.gov.in/",
    sources=[NSAP],
    aliases=["IGNWPS", "widow pension", "Vidhawa Pension", "विधवा पेंशन", "বিধবা ভাতা", "விதவை ஓய்வூதியம்", "వితంతు పెన్షన్"],
)
scheme(
    "igndps",
    name="PM Divyangjan Pension: disability pension (earlier IGNDPS)",
    department="Ministry of Rural Development (National Social Assistance Programme)",
    categories=["pension", "disability"],
    summary="A monthly pension for people with a disability of 40% or more from families below the poverty line.",
    benefits=[
        "Central assistance of Rs 375 per month up to 79 years and Rs 625 per month from 80 years, plus any State top-up."
    ],
    eligibility=[
        "The applicant must have a certified disability of 40 percent or more.",
        "The applicant must belong to a household below the poverty line (BPL). There is no minimum age.",
    ],
    exclusions=[],
    rule=ALL(
        C("disability_percent", "gte", 40, "3.1", "certified disability of 40 percent or more"),
        C("is_bpl", "eq", True, "3.2", "must belong to a household below the poverty line (BPL)"),
    ),
    cautions=[
        "The 40% threshold, removal of the minimum age and higher rates were approved on 14 October 2026, with guidelines due within three months. Until your State applies them, the older rule (80% and age 18 or above) may still be used."
    ],
    documents=["disability_certificate", "age_proof", "ration_card", "aadhaar", "bank_passbook"],
    steps=[
        "Get a disability certificate from the medical authority.",
        "Apply to the Gram Panchayat or municipality, or through the UMANG app.",
        "The pension is paid into your bank or post office account.",
    ],
    portal="https://nsap.nic.in/",
    apply_url="https://web.umang.gov.in/",
    sources=[NSAP],
    aliases=["IGNDPS", "disability pension", "Divyangjan Pension", "दिव्यांग पेंशन", "विकलांग पेंशन", "প্রতিবন্ধী ভাতা"],
)
scheme(
    "post_matric_sc",
    name="PMS-SC: Post-Matric Scholarship for Scheduled Caste students",
    department="Ministry of Social Justice and Empowerment",
    categories=["education", "financial"],
    summary="Fees and an academic allowance for Scheduled Caste students after Class X.",
    benefits=["Reimbursement of compulsory fees and an academic allowance for studies after Class X."],
    eligibility=[
        "The student must belong to a Scheduled Caste.",
        "The student must be studying at post-matriculation level, that is, after Class X.",
        "The annual income of the parents or guardians from all sources must not exceed Rs 2.5 lakh.",
    ],
    exclusions=[],
    rule=ALL(
        C("social_category", "eq", "sc", "3.1", "must belong to a Scheduled Caste"),
        C("education_level", "eq", "post_matric", "3.2", "must be studying at post-matriculation level"),
        C("annual_income", "lte", 250000, "3.3", "must not exceed Rs 2.5 lakh"),
    ),
    cautions=["States run the scheme and set their own application dates."],
    documents=[
        "caste_certificate",
        "income_certificate",
        "enrolment_certificate",
        "marksheet",
        "aadhaar",
        "bank_passbook",
    ],
    steps=[
        "Apply on the National Scholarship Portal or your State's scholarship portal while applications are open.",
        "Your institution verifies the application.",
        "The scholarship is paid into the student's bank account.",
    ],
    portal="https://scholarships.gov.in/",
    apply_url="https://scholarships.gov.in/",
    sources=[
        pib(
            2298357,
            "Central Government strengthens access to higher education for SC students through the Post-Matric Scholarship Scheme",
            "2026-08-12",
        )
    ],
    aliases=["PMS-SC", "post matric scholarship", "post-matric scholarship", "छात्रवृत्ति", "স্কলারশিপ"],
)
scheme(
    "pmmvy",
    name="PMMVY: Pradhan Mantri Matru Vandana Yojana",
    department="Ministry of Women and Child Development",
    categories=["women", "health", "financial"],
    summary="Rs 5,000 for a first child, and Rs 6,000 for a second child who is a girl.",
    benefits=["Rs 5,000 in two instalments for the first child, and Rs 6,000 for the second child if she is a girl."],
    eligibility=[
        "The beneficiary must be a pregnant woman.",
        "The beneficiary must be an adult; the exact limit is 18 years and 7 months at childbirth, so she must be at least 18 years old.",
        "The benefit covers the first living child, and a second child if that child is a girl, so she may have at most one living child.",
        "She must belong to a listed group: family income below Rs 8 lakh a year, a BPL ration card, Scheduled Caste or Scheduled Tribe, or a disability of 40 percent or more.",
    ],
    exclusions=["Women employed by the Central or a State Government or a public sector undertaking are not eligible."],
    rule=ALL(
        C("gender", "eq", "female", "3.1", "must be a pregnant woman"),
        C("is_pregnant", "eq", True, "3.1", "must be a pregnant woman"),
        C("age", "gte", 18, "3.2", "must be at least 18 years old"),
        C("num_children", "lte", 1, "3.3", "may have at most one living child"),
        ANY(
            C("annual_income", "lt", 800000, "3.4", "family income below Rs 8 lakh a year"),
            C("is_bpl", "eq", True, "3.4", "a BPL ration card"),
            C("social_category", "in", ["sc", "st"], "3.4", "Scheduled Caste or Scheduled Tribe"),
            C("disability_percent", "gte", 40, "3.4", "a disability of 40 percent or more"),
        ),
        NOT(
            C(
                "is_govt_employee",
                "eq",
                True,
                "4.1",
                "employed by the Central or a State Government or a public sector undertaking are not eligible",
            )
        ),
    ),
    cautions=[
        "For a second child the benefit is paid only if the child is a girl.",
        "Holders of an e-Shram card, MGNREGA job card, PM-JAY card or NFSA ration card and women PM-KISAN farmers also qualify.",
        "Mothers can still register within 270 days after the birth.",
    ],
    documents=["aadhaar", "pregnancy_record", "bank_passbook", "income_certificate"],
    steps=[
        "Register the pregnancy at an Anganwadi Centre or health facility.",
        "Apply through the Anganwadi worker, ASHA or the PMMVY portal.",
        "Instalments follow the antenatal check-up, birth registration and first vaccinations.",
    ],
    portal="https://pmmvy.wcd.gov.in/",
    apply_url="https://pmmvy.wcd.gov.in/",
    sources=[
        src(
            "PMMVY: frequently asked questions",
            "https://pmmvy.wcd.gov.in/Home/FrequentlyAskedQuestions",
            "Ministry of Women and Child Development",
        ),
        src(
            "PMMVY Scheme Implementation Guidelines",
            "https://wcd.gov.in/images/uploaded/1710109969_IuPuOPPEYF.pdf",
            "Ministry of Women and Child Development",
        ),
    ],
    aliases=["PMMVY", "Matru Vandana", "मातृ वंदना", "মাতৃ বন্দনা", "மாத்ரு வந்தனா", "మాతృ వందన"],
)
scheme(
    "standup_india",
    name="Stand-Up India",
    department="Ministry of Finance (Department of Financial Services)",
    categories=["enterprise", "women", "financial"],
    summary="Bank loans of Rs 10 lakh to Rs 1 crore for women, SC and ST entrepreneurs starting a new business.",
    benefits=[
        "Loans above Rs 10 lakh and up to Rs 1 crore, covering up to 85% of the project cost, with a credit guarantee."
    ],
    eligibility=[
        "The entrepreneur must be 18 years of age or above.",
        "The loan is only for a new (greenfield) enterprise in manufacturing, services, trading or activities allied to agriculture.",
        "The entrepreneur must be a woman, or must belong to a Scheduled Caste or Scheduled Tribe.",
    ],
    exclusions=[],
    rule=ALL(
        C("age", "gte", 18, "3.1", "must be 18 years of age or above"),
        C("is_starting_new_enterprise", "eq", True, "3.2", "only for a new (greenfield) enterprise"),
        ANY(
            C("gender", "eq", "female", "3.3", "must be a woman"),
            C("social_category", "in", ["sc", "st"], "3.3", "must belong to a Scheduled Caste or Scheduled Tribe"),
        ),
    ),
    cautions=[
        "In a company or partnership, at least 51% must be held by an eligible entrepreneur.",
        "The bank decides on the loan and the applicant must not be in default.",
    ],
    documents=["aadhaar", "caste_certificate", "address_proof", "project_report", "bank_statement"],
    steps=[
        "Prepare a project report with the cost and funding.",
        "Apply at a scheduled commercial bank branch.",
        "The bank assesses the proposal and decides.",
    ],
    portal=None,
    apply_url=None,
    sources=[pib(2334978, "Cabinet approves continuation of Stand-Up India Scheme", "2026-11-11")],
    aliases=["Stand-Up India", "Standup India", "Stand Up India", "स्टैंड अप इंडिया", "স্ট্যান্ড আপ ইন্ডিয়া"],
)
scheme(
    "pm_svanidhi",
    name="PM SVANidhi: PM Street Vendor's AtmaNirbhar Nidhi",
    department="Ministry of Housing and Urban Affairs",
    categories=["livelihood", "financial"],
    summary="Collateral-free loans for street vendors, starting at Rs 15,000.",
    benefits=[
        "Collateral-free loans of up to Rs 15,000, then Rs 25,000, then Rs 50,000 as each is repaid. Lending continues until 31 March 2030."
    ],
    eligibility=["The applicant must be a street vendor."],
    exclusions=[],
    rule=C("occupation", "eq", "street_vendor", "3.1", "The applicant must be a street vendor"),
    cautions=[
        "You need a certificate of vending, a vendor identity card, or a letter of recommendation from the urban local body.",
        "Coverage is being extended in phases from towns to census towns and peri-urban areas.",
    ],
    documents=["vending_certificate", "aadhaar", "bank_passbook", "mobile_number"],
    steps=[
        "Get a vending certificate, identity card or letter of recommendation from the urban local body.",
        "Apply on the PM SVANidhi portal or at a Common Service Centre.",
        "Repay on time to qualify for the next, larger loan.",
    ],
    portal="https://pmsvanidhi.mohua.gov.in/",
    apply_url="https://pmsvanidhi.mohua.gov.in/",
    sources=[pib(2206995, "SVANidhi: Empowering Street Vendors", "2025-12-20")],
    aliases=["SVANidhi", "PM SVANidhi", "स्वनिधि", "স্বনিধি", "ஸ்வநிதி", "స్వనిధి"],
)
scheme(
    "vbgramg",
    name="VB-G RAM G: Viksit Bharat Guarantee for Rozgar and Ajeevika Mission (Gramin)",
    department="Ministry of Rural Development",
    categories=["employment"],
    summary="125 days of guaranteed wage work a year for rural households. It replaced MGNREGA on 1 July 2026.",
    benefits=[
        "A legal guarantee of 125 days of wage employment per rural household in every financial year, with wages paid to a bank or post office account."
    ],
    eligibility=[
        "The household must live in a rural area.",
        "Adult members, that is, persons 18 years of age or above, who volunteer for unskilled manual work can apply.",
    ],
    exclusions=[],
    rule=ALL(
        C("residence", "eq", "rural", "3.1", "The household must live in a rural area"),
        C("age", "gte", 18, "3.2", "persons 18 years of age or above"),
    ),
    cautions=["MGNREGA job cards with e-KYC stay valid until the new Gramin Rozgar Guarantee Card is issued."],
    documents=["aadhaar", "bank_passbook", "job_card", "photo"],
    steps=[
        "Register the household at the Gram Panchayat, or keep using an e-KYC verified job card.",
        "Ask for work, orally, in writing or digitally.",
        "If work is not given within 15 days, an unemployment allowance is due.",
    ],
    portal="https://vbgramg.dord.gov.in/",
    apply_url=None,
    sources=[
        pib(
            2259703,
            "Historic commencement of Viksit Bharat - Guarantee for Rozgar and Ajeevika Mission (Gramin)",
            "2026-05-11",
        )
    ],
    launched_on="2026-07-01",
    aliases=[
        "VB-G RAM G",
        "G RAM G",
        "rural employment guarantee",
        "Viksit Bharat Guarantee",
        "job card",
        "रोजगार गारंटी",
        "কর্মসংস্থান নিশ্চয়তা",
    ],
)
scheme(
    "mgnrega",
    name="MGNREGA: Mahatma Gandhi National Rural Employment Guarantee Act",
    department="Ministry of Rural Development",
    categories=["employment"],
    status="superseded",
    superseded_by="vbgramg",
    status_note="Repealed from 1 July 2026 and replaced by VB-G RAM G, which guarantees 125 days instead of 100.",
    summary="The earlier rural employment guarantee of 100 days a year.",
    benefits=["Until 30 June 2026: 100 days of wage employment a year for rural households."],
    eligibility=[],
    exclusions=[],
    rule=None,
    cautions=[],
    documents=[],
    steps=["Job cards with e-KYC remain valid under the new scheme."],
    portal=None,
    apply_url=None,
    sources=[
        pib(
            2259703,
            "Historic commencement of Viksit Bharat - Guarantee for Rozgar and Ajeevika Mission (Gramin)",
            "2026-05-11",
        )
    ],
    aliases=["MGNREGA", "NREGA", "100 days work", "मनरेगा", "নরেগা", "মনরেগা", "100 দিনের কাজ"],
)

# ---- West Bengal --------------------------------------------------------------------------------------------
scheme(
    "annapurna_wb",
    name="Annapurna Yojana (West Bengal)",
    state="west_bengal",
    department="Women and Child Development and Social Welfare Department, Government of West Bengal",
    categories=["women", "financial"],
    summary="Rs 3,000 a month for women aged 25 to 60 in West Bengal. It replaced Lakshmir Bhandar in June 2026.",
    benefits=["Rs 3,000 per month, paid directly into the woman's own Aadhaar-linked bank account."],
    eligibility=[
        "The applicant must be a woman.",
        "The applicant must be a resident of West Bengal.",
        "The applicant must be aged between 25 and 60 years.",
    ],
    exclusions=[
        "Women who pay income tax are not eligible.",
        "Women in permanent government employment, or drawing a regular salary or pension from a government or government-aided body, are not eligible.",
    ],
    rule=ALL(
        C("gender", "eq", "female", "3.1", "must be a woman"),
        WB("3.2"),
        C("age", "gte", 25, "3.3", "aged between 25 and 60 years"),
        C("age", "lte", 60, "3.3", "aged between 25 and 60 years"),
        NOT(C("is_income_taxpayer", "eq", True, "4.1", "Women who pay income tax are not eligible")),
        NOT(C("is_govt_employee", "eq", True, "4.2", "Women in permanent government employment")),
    ),
    cautions=[
        "Reports differ on whether new applications are open at the moment. Check the State portal or your BDO office before relying on this.",
        "Lakshmir Bhandar beneficiaries were moved to this scheme automatically, except names removed in the 2026 electoral roll revision.",
        "A press report from December 2026 mentions a limit of two women per family. We could not confirm it from an official source.",
    ],
    documents=["voter_id", "aadhaar", "bank_passbook", "mobile_number"],
    steps=[
        "Fill in the Family Level Data Collection form.",
        "Submit it at the BDO or SDO office, at a Kolkata Municipal Corporation ward office, or online on the State social registry portal.",
        "Payment is made by direct benefit transfer after verification.",
    ],
    portal="https://wb.gov.in/government-schemes-details-annaapurna-yojana.aspx",
    apply_url="https://socialsecurity.wb.gov.in/",
    sources=[
        src(
            "Annapurna Yojana",
            "https://wb.gov.in/government-schemes-details-annaapurna-yojana.aspx",
            "Government of West Bengal",
        ),
        src(
            "West Bengal government to roll out Annapurna scheme with monthly aid of 3,000 rupees for women from June 1",
            "https://newsonair.gov.in/west-bengal-government-to-roll-out-annapurna-scheme-with-monthly-aid-of-3000-rupees-for-women-from-june-1/",
            AIR,
            "2026-05-19",
        ),
    ],
    launched_on="2026-06-01",
    aliases=["Annapurna", "Annapurna Yojana", "Annapurna Bhandar", "অন্নপূর্ণা", "अन्नपूर्णा"],
)
scheme(
    "lakshmir_bhandar",
    name="Lakshmir Bhandar (West Bengal)",
    state="west_bengal",
    department="Women and Child Development and Social Welfare Department, Government of West Bengal",
    categories=["women", "financial"],
    status="superseded",
    superseded_by="annapurna_wb",
    status_note="Replaced by Annapurna Yojana from June 2026. Existing beneficiaries were moved automatically.",
    summary="The earlier monthly support for women in West Bengal.",
    benefits=["No longer open. See Annapurna Yojana."],
    eligibility=[],
    exclusions=[],
    rule=None,
    cautions=[],
    documents=[],
    steps=["Existing beneficiaries do not need to apply again."],
    portal=None,
    apply_url=None,
    sources=[
        src(
            "West Bengal government to roll out Annapurna scheme with monthly aid of 3,000 rupees for women from June 1",
            "https://newsonair.gov.in/west-bengal-government-to-roll-out-annapurna-scheme-with-monthly-aid-of-3000-rupees-for-women-from-june-1/",
            AIR,
            "2026-05-19",
        )
    ],
    aliases=["Lakshmir Bhandar", "Laxmir Bhandar", "Lakshmi Bhandar", "লক্ষ্মীর ভাণ্ডার", "লক্ষ্মীর ভান্ডার", "लक्ष्मी भंडार"],
)
scheme(
    "swasthya_sathi",
    name="Swasthya Sathi (West Bengal)",
    state="west_bengal",
    department="Department of Health and Family Welfare, Government of West Bengal",
    categories=["health"],
    status="superseded",
    superseded_by="pm_jay",
    status_note="Members are being moved into Ayushman Bharat PM-JAY, which West Bengal joined on 8 June 2026. A separate State scheme is planned for those who do not qualify.",
    summary="The State health card, now being merged into Ayushman Bharat.",
    benefits=["Cover of up to Rs 5 lakh per family per year, being continued through Ayushman Bharat."],
    eligibility=[],
    exclusions=[],
    rule=None,
    cautions=[],
    documents=[],
    steps=[
        "If you hold a Swasthya Sathi card, ask at an empanelled hospital or your block office how to get an Ayushman card."
    ],
    portal="https://swasthyasathi.gov.in/",
    apply_url=None,
    sources=[pib(2270375, "West Bengal becomes 36th State/UT to implement Ayushman Bharat PM-JAY", "2026-06-08")],
    aliases=["Swasthya Sathi", "স্বাস্থ্য সাথী", "स्वास्थ्य साथी"],
)
scheme(
    "kanyashree",
    name="Kanyashree Prakalpa / Kanyaratna (West Bengal)",
    state="west_bengal",
    department="Women and Child Development and Social Welfare Department, Government of West Bengal",
    categories=["education", "women", "financial"],
    summary="A yearly scholarship for unmarried schoolgirls aged 13 to 18, and Rs 25,000 for those still studying at 18.",
    benefits=[
        "An annual scholarship of Rs 1,000 for girls aged 13 to 18, and a one-time grant of Rs 25,000 after turning 18 if still studying and unmarried."
    ],
    eligibility=[
        "The applicant must be a girl.",
        "The applicant must be a resident of West Bengal.",
        "The applicant must be between 13 and 18 completed years of age.",
        "The applicant must be unmarried.",
        "The applicant must be enrolled in Class 8 or above in a recognised school, madrasah, open school or vocational course.",
        "Annual family income must not exceed Rs 1,20,000. The limit is waived for girls with a disability of 40 percent or more and for girls who have lost both parents.",
    ],
    exclusions=[],
    rule=ALL(
        C("gender", "eq", "female", "3.1", "must be a girl"),
        WB("3.2"),
        C("age", "gte", 13, "3.3", "between 13 and 18 completed years of age"),
        C("age", "lte", 18, "3.3", "between 13 and 18 completed years of age"),
        C("marital_status", "eq", "single", "3.4", "must be unmarried"),
        C("school_class", "gte", 8, "3.5", "enrolled in Class 8 or above"),
        ANY(
            C("annual_income", "lte", 120000, "3.6", "Annual family income must not exceed Rs 1,20,000"),
            C("disability_percent", "gte", 40, "3.6", "waived for girls with a disability of 40 percent or more"),
        ),
    ),
    cautions=[
        "Sources conflict on the income limit: the official FAQ gives Rs 1,20,000, while several listings say it has been relaxed. If your family earns more, ask the school before ruling this out.",
        "The Chief Minister announced in August 2026 that the scheme will be called Kanyaratna and the annual amount will rise to Rs 2,000 from 2027.",
    ],
    documents=[
        "birth_certificate",
        "unmarried_declaration",
        "enrolment_certificate",
        "income_certificate",
        "bank_passbook",
        "photo",
    ],
    steps=[
        "Ask the school or college for the Kanyashree form.",
        "Return it to the institution with the documents.",
        "The institution uploads the application and the money is paid into the girl's own account.",
    ],
    portal="https://kanyashree.wb.gov.in/",
    apply_url=None,
    sources=[
        src(
            "FAQ: Kanyashree Prakalpa",
            "https://www.wbkanyashree.gov.in/readwrite/notice_publications/FAQ%20KP.pdf",
            "Government of West Bengal",
        ),
        src(
            "Kanyashree Prakalpa",
            "https://web.umang.gov.in/landing/scheme/detail/kanyashree-prakalpa_wbkanyashree.html",
            "UMANG, Government of India",
        ),
    ],
    aliases=["Kanyashree", "Kanyaratna", "Kanya Ratna", "কন্যাশ্রী", "কন্যারত্ন", "कन्याश्री"],
)
scheme(
    "rupashree",
    name="Rupashree Prakalpa (West Bengal)",
    state="west_bengal",
    department="Women and Child Development and Social Welfare Department, Government of West Bengal",
    categories=["women", "financial"],
    summary="A one-time grant of Rs 25,000 towards a daughter's first marriage.",
    benefits=["A one-time grant of Rs 25,000 at the time of marriage."],
    eligibility=[
        "The applicant must be a woman of 18 years or above.",
        "The applicant must be a resident of West Bengal: born there, living there for the last 5 years, or with parents who are permanent residents.",
        "The applicant must be unmarried, and the proposed marriage must be her first.",
        "The applicant must have a marriage fixed; the groom must be 21 years or older.",
        "Annual family income must not exceed Rs 1.5 lakh.",
    ],
    exclusions=[],
    rule=ALL(
        C("gender", "eq", "female", "3.1", "must be a woman of 18 years or above"),
        C("age", "gte", 18, "3.1", "must be a woman of 18 years or above"),
        WB("3.2"),
        C("marital_status", "eq", "single", "3.3", "must be unmarried"),
        C("is_getting_married", "eq", True, "3.4", "must have a marriage fixed"),
        C("annual_income", "lte", 150000, "3.5", "must not exceed Rs 1.5 lakh"),
    ),
    cautions=[
        "We found no official statement on this scheme since the change of State government in May 2026. Confirm that it is open before planning around it.",
        "Apply between 30 and 60 days before the wedding.",
    ],
    documents=[
        "age_proof",
        "unmarried_declaration",
        "income_certificate",
        "address_proof",
        "bank_passbook",
        "marriage_proof",
        "groom_age_proof",
        "photo",
    ],
    steps=[
        "Collect the free form from the BDO office (rural), SDO office (municipal) or municipal commissioner (corporation), or download it.",
        "Submit it 30 to 60 days before the wedding with proof of the marriage.",
        "The grant is paid to the applicant's bank account after verification.",
    ],
    portal="https://wbrupashree.gov.in/",
    apply_url="https://wbrupashree.gov.in/",
    sources=[
        src(
            "FAQ: Rupashree Prakalpa",
            "https://wbrupashree.gov.in/admin/searchapplicant_public/User_manual/faq_eng",
            "Government of West Bengal",
        ),
        src("Rupashree Prakalpa", "https://coochbehar.gov.in/rupashree/", "District Administration, Cooch Behar"),
    ],
    aliases=["Rupashree", "Rupasree", "রূপশ্রী", "रूपश्री"],
)
scheme(
    "krishak_bandhu",
    name="Krishak Bandhu (Natun) (West Bengal)",
    state="west_bengal",
    department="Department of Agriculture, Government of West Bengal",
    categories=["agriculture", "financial"],
    summary="Up to Rs 10,000 a year for farmers in West Bengal, with a minimum of Rs 4,000.",
    benefits=[
        "Up to Rs 10,000 a year for 1 acre or more of cultivable land, and at least Rs 4,000 for less than 1 acre, in two instalments.",
        "A one-time payment to the family if a farmer aged 18 to 60 dies.",
    ],
    eligibility=[
        "The applicant must be a resident of West Bengal.",
        "The applicant must be a farmer with cultivable land in the Record of Rights, or a recorded sharecropper (bhagchasi).",
    ],
    exclusions=[],
    rule=ALL(
        WB(),
        ANY(
            C("land_holding_hectares", "gt", 0, "3.2", "a farmer with cultivable land in the Record of Rights"),
            C("is_recorded_sharecropper", "eq", True, "3.2", "a recorded sharecropper (bhagchasi)"),
        ),
    ),
    cautions=[
        "Recorded sharecroppers are named in the original order; the sources we could read for the revised scheme do not repeat it. Ask the Block Agriculture office.",
        "Press reports describe a re-verification of beneficiaries in 2026.",
    ],
    documents=["land_record", "voter_id", "aadhaar", "bank_passbook", "mobile_number"],
    steps=[
        "Fill in the application form and self-declaration.",
        "Submit it at the Block Agriculture office or a government camp.",
        "Check the status on the Krishak Bandhu portal.",
    ],
    portal="https://krishakbandhu.wb.gov.in/",
    apply_url="https://krishakbandhu.wb.gov.in/",
    sources=[
        src(
            "Krishak Bandhu (Natun)",
            "https://agriculture.wb.gov.in/krishak-bandhu-natun-",
            "Department of Agriculture, West Bengal",
        ),
        src(
            "Revised SOP of Krishak Bandhu (Assured Income) Scheme",
            "https://krishakbandhu.wb.gov.in/download_notification9",
            "Department of Agriculture, West Bengal",
        ),
    ],
    aliases=["Krishak Bandhu", "Krishakbandhu", "কৃষক বন্ধু", "কৃষকবন্ধু", "कृषक बंधु"],
)
scheme(
    "sabooj_sathi",
    name="Sabooj Sathi / SARATHI (West Bengal)",
    state="west_bengal",
    department="Backward Classes Welfare Department, Government of West Bengal",
    categories=["education"],
    summary="A free bicycle for Class 9 students in government and government-aided schools.",
    benefits=["A free bicycle."],
    eligibility=[
        "The student must be a resident of West Bengal.",
        "The student must be studying in Class 9 in the current session.",
        "The student must be enrolled in a government-run or government-aided school or madrasah.",
    ],
    exclusions=[],
    rule=ALL(
        WB(quote="must be a resident of West Bengal"),
        C("school_class", "eq", 9, "3.2", "must be studying in Class 9"),
        C("attends_govt_school", "eq", True, "3.3", "a government-run or government-aided school or madrasah"),
    ),
    cautions=[
        "The original scheme covered Classes 9 to 12; recent sources describe distribution to Class 9 only, under the name SARATHI.",
        "There is no individual application. The school prepares the list.",
    ],
    documents=["enrolment_certificate"],
    steps=[
        "The school enters eligible students on the State portal.",
        "Bicycles are handed out at the school or a distribution camp.",
    ],
    portal="https://wbsaboojsathi.gov.in/",
    apply_url=None,
    sources=[
        src(
            "Sabooj Sathi scheme",
            "https://wb.gov.in/government-schemes-details-saboojsathi.aspx",
            "Government of West Bengal",
        ),
        src(
            "Sarathi Scheme of West Bengal",
            "https://schemes.vikaspedia.in/viewcontent/schemesall/state-specific-schemes/welfare-schemes-of-west-bengal/sarathi-scheme-of-west-bengal?lgn=en",
            "Vikaspedia, Government of India",
        ),
    ],
    aliases=["Sabooj Sathi", "Sabuj Sathi", "Sarathi scheme", "সবুজ সাথী", "सबुज साथी"],
)


def main() -> None:
    for sub in ("schemes", "guidelines", "rules"):
        folder = OUT / sub
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.iterdir():
            old.unlink()
    for sid, s in SCHEMES.items():
        text = guideline_markdown(s)
        (OUT / "guidelines" / f"{sid}.md").write_text(text, encoding="utf-8")
        rule = s.pop("rule")
        if rule is not None:
            rules = SchemeRules(scheme_id=sid, rule=rule, extracted_by="catalog")
            doc = parse_guideline(sid, text)
            for c in rules.conditions():
                if c.citation.quote not in doc.section_text(c.citation.section):
                    raise SystemExit(f"{sid}: quote not in clause {c.citation.section}: {c.citation.quote!r}")
            (OUT / "rules" / f"{sid}.json").write_text(json.dumps(rules.model_dump(mode="json"), indent=2) + "\n")
        entry = {
            "scheme_id": sid,
            "name": s["name"],
            "level": "state" if s.get("state") else "central",
            "state": s.get("state"),
            "status": s.get("status", "active"),
            "superseded_by": s.get("superseded_by"),
            "status_note": s.get("status_note"),
            "added_on": CHECKED_ON,
            "launched_on": s.get("launched_on"),
            "last_verified_on": CHECKED_ON,
            "needs_human_check": not any(x["checked"] == "full" for x in s["sources"]),
            **{
                k: s[k]
                for k in "department categories summary benefits eligibility exclusions cautions documents steps "
                "portal apply_url sources aliases".split()
            },
        }
        (OUT / "schemes" / f"{sid}.json").write_text(
            json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    print(f"wrote {len(SCHEMES)} catalogue entries to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
