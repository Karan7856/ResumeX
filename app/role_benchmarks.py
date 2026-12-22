from hashlib import sha256
import json


MARKET_SOURCE = "https://www.onetonline.org/link/demand/15-2051.01"
CRITERIA = (
    ("SQL or MySQL", 25, "Xeno line 26, TAP lines 21 and 27, and PHENOM line 32 support SQL. This benchmark also accepts MySQL as evidence of SQL experience."),
    ("Power BI", 25, "TAP line 22 and Medoc Health line 88 describe dashboard duties. Power BI appears in 20% of the O*NET BI sample."),
    ("Python", 10, "FischerJordan line 48 and PHENOM line 30 name Python. It appears in 20% of the O*NET BI sample."),
    ("Exploratory data analysis or EDA", 5, "Medoc Health line 89 describes identifying trends and patterns in data."),
    ("Data cleaning", 5, "TAP line 20 and PHENOM line 21 describe data cleaning."),
    ("Data validation", 5, "TAP line 21 and Medoc Health line 91 describe data validation."),
    ("Communication or Teamwork or Collaboration or Problem solving or Critical thinking or Adaptability or Leadership or Time management or Attention to detail or Stakeholder management or Presentation skills", 10,
     "Xeno line 28 and FischerJordan line 63 call for communication. The role benchmark also accepts evidence of other soft skills in this group."),
    ("Excel or Google Sheets", 7.5, "TAP line 28 names both spreadsheet tools. Excel appears in 17% of the O*NET BI sample."),
    ("KPI reporting", 7.5, "TAP line 22 describes producing KPI reports and tracking performance."),
)


DATA_ENGINEER_CRITERIA = (
    ("SQL", 20, "Techmicra line 23, Battery Smart line 87, and Devco Services line 60 list SQL. Practice joins, aggregation, and query debugging in a relational database."),
    ("ETL or ELT or Data pipelines", 20, "Battery Smart lines 78 and 90 and Devco Services lines 41–56 describe ETL and pipeline work. Amazon India asks for ETL pipeline experience."),
    ("Python or Java or Scala", 15, "Techmicra line 23 and Battery Smart line 88 name Python. Devco Services line 54 accepts Python, Java, or Scala."),
    ("Data modeling or Data warehousing", 15, "Battery Smart lines 81 and 90, Devco Services line 46, and Quantiphi line 67 support modeling or warehousing. Amazon India names both."),
    ("Cloud computing or AWS or Azure or GCP or Google Cloud", 10, "Battery Smart line 92 asks for cloud fundamentals and names several platforms as examples. Devco Services line 41 describes Google Cloud pipeline work."),
    ("Data quality or Data validation or Data profiling", 15, "Battery Smart line 80, Devco Services line 45, and Quantiphi lines 68–69 describe quality checks, profiling, validation, and troubleshooting."),
    ("Communication or Collaboration or Teamwork", 5, "Techmicra line 24 and Devco Services line 57 call for communication. Mactores line 75 describes cross-functional collaboration."),
)

DATA_ENGINEER_GOOD_TO_HAVE = (
    "Spark, PySpark, or Apache Beam for distributed processing. Mactores seeks Spark exposure. Battery Smart lists Spark as a bonus.",
    "Airflow or Cloud Composer for workflow orchestration, and dbt for reusable SQL transformations and tests.",
    "Experience with a cloud warehouse such as BigQuery, Redshift, or Snowflake.",
    "Kafka or Pub/Sub for streaming, and Databricks for teams using a lakehouse.",
    "Git, data structures, documentation, and CI/CD. Some employers explicitly ask for these fundamentals, including Git and data structures at Battery Smart.",
    "Power BI, Tableau, or Looker for hybrid reporting roles, and a documented pipeline project to demonstrate practical experience.",
)

FRONTEND_CRITERIA = (
    ("JavaScript", 20, "PlatinumRx line 50 and Merkle Science line 30 require JavaScript foundations. Practice browser events, the DOM, and asynchronous code."),
    ("React or Angular or Vue", 20, "NxtPe lines 55–56 ask for React and Hooks. MoveInSync line 30 accepts Angular or React, and Kanerika lines 84 and 98 name Vue as another stack option."),
    ("TypeScript", 10, "CtrlB line 25 asks for React and TypeScript projects. FOXO line 63 asks for TypeScript fundamentals. Merkle Science line 37 lists it as good to have."),
    ("HTML or HTML5", 10, "PlatinumRx line 50 and NxtPe line 54 name HTML. Use semantic elements and accessible forms."),
    ("CSS or CSS3", 10, "NxtPe lines 54 and 59 and Merkle Science lines 30 and 33 support CSS and responsive layout. Practice Flexbox, Grid, and cross-browser layouts."),
    ("REST APIs or API integration", 10, "NxtPe line 58 and Merkle Science line 32 ask for REST API understanding. Demonstrate loading states, JSON handling, and graceful errors."),
    ("Git", 5, "PlatinumRx line 53, NxtPe line 57, and Merkle Science line 34 name Git. Show version control and collaborative workflows."),
    ("Frontend testing or Unit testing or Jest or React Testing Library or Playwright or Cypress", 5, "Merkle Science line 27 and FOXO line 59 describe tested code. Valtech names unit and component tests and their tooling."),
    ("Web accessibility or WCAG or A11y", 5, "Pro Desk line 101 and Kanerika line 82 describe accessibility duties. Valtech explicitly lists WCAG."),
    ("Web performance or Core Web Vitals or Lighthouse", 5, "PlatinumRx line 42 and Pro Desk line 101 describe performance work. Valtech names Core Web Vitals and Lighthouse."),
)

FRONTEND_GOOD_TO_HAVE = (
    "Next.js and rendering strategies, including SSR and SSG. Confirm the framework expected by each employer.",
    "State and server-data libraries such as Redux, Zustand, React Query, or RxJS where the stack uses them.",
    "Figma handoff, component libraries, and design systems. Pro Desk explicitly asks for design-to-code ability.",
    "Tailwind CSS, Sass, or a UI library, plus build and delivery tools such as Vite, Webpack, or CI/CD.",
    "GraphQL, headless CMS integration, and SEO where the product needs them.",
    "A deployed portfolio project with working API integration, responsive layouts, and tests. Practice debugging, explaining tradeoffs, and DSA for employers that assess it.",
)


QUALITY_ENGINEER_CRITERIA = (
    ("Test case design or Test planning or Manual testing or Functional testing or Regression testing", 25,
     "Econship lines 25–27 and Merkle Science line 67 support test design and execution. Practice negative cases, boundary values, and regression coverage."),
    ("Test automation or Playwright or Selenium or Cypress", 20,
     "Merkle Science line 68 accepts automation framework exposure. SecNinjaz line 31 names Selenium or Playwright. Show one automated suite with assertions."),
    ("API testing or Postman or REST Assured or SoapUI", 15,
     "Econship line 40 and Merkle Science line 69 ask for API testing. PTC line 40 treats it as preferred. Show status, response, and error-case checks."),
    ("Python or JavaScript or TypeScript or Java", 10,
     "ATI Motors line 83 and SecNinjaz line 32 name Python. Merkle Science line 66 favors TypeScript or JavaScript. Java is another scripting option in Teradyne's posting."),
    ("Defect reporting or Bug tracking or Debugging or Root cause analysis", 15,
     "ATI Motors lines 71–72 and 87 and Scaler AI Labs lines 29–30 support reproducible bug reports, diagnosis, and fix verification."),
    ("SDLC or STLC", 10,
     "ATI Motors line 86, Hexaview line 32, and SecNinjaz line 33 name lifecycle knowledge. Show where test design, execution, and release checks fit."),
    ("Git", 5,
     "Merkle Science line 70 asks for Git and collaborative workflows. ATI Motors line 78 names Git in its responsibilities."),
)

QUALITY_ENGINEER_GOOD_TO_HAVE = (
    "SQL and database validation. Econship explicitly requests it, while Merkle Science and PTC list it as a plus.",
    "CI/CD test execution with GitHub Actions, Jenkins, or an equivalent runner.",
    "Jira or a test management tool such as TestRail. Practice clear reproduction steps, severity, and fix verification.",
    "Performance and load testing with JMeter, and accessibility testing with WCAG and axe. SecNinjaz explicitly asks for accessibility basics.",
    "Mobile or embedded validation with tools appropriate to the role, including Detox or Maestro for mobile and SIL or HIL for hardware-integrated teams.",
)


def quality_engineer_benchmark(reviewed):
    return _build(reviewed, "quality-engineer",
                  "https://jobs.teradyne.com/Teradyne/job/Software-Quality-Assurance-Engineer-%28Teradyne%2C-India%29/1423794000/",
                  "Teradyne India Software QA Engineer posting, November 2026", QUALITY_ENGINEER_CRITERIA,
                  good_to_have=QUALITY_ENGINEER_GOOD_TO_HAVE)


def frontend_benchmark(reviewed):
    return _build(reviewed, "frontend-developer",
                  "https://job-boards.greenhouse.io/valtech/jobs/5036466101",
                  "Valtech India Frontend Developer posting", FRONTEND_CRITERIA,
                  good_to_have=FRONTEND_GOOD_TO_HAVE)


def data_analyst_benchmark(reviewed):
    return _build(reviewed, "data-analyst", MARKET_SOURCE, "O*NET 2025 US BI job-posting data", CRITERIA)


def data_engineer_benchmark(reviewed):
    return _build(reviewed, "data-engineer",
                  "https://www.amazon.jobs/en/jobs/10597397/data-engineer-i-spiv-data-engineering",
                  "Amazon India Data Engineer I posting, November 2026", DATA_ENGINEER_CRITERIA,
                  good_to_have=DATA_ENGINEER_GOOD_TO_HAVE)


def _build(reviewed, prefix, market_source, market_label, criteria, *, good_to_have=()):
    payload = {
        "kind": "role_benchmark",
        "role_id": reviewed["role_id"],
        "reviewed_version": reviewed["version"],
        "market_source": market_source,
        "market_label": market_label,
        "criteria": [
            {"id": f"{prefix}-{index}", "skill": skill, "weight": weight, "rationale": rationale, "options": []}
            for index, (skill, weight, rationale) in enumerate(criteria, 1)
        ],
    }
    if good_to_have:
        payload["good_to_have"] = good_to_have
    return {**payload, "version": sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()}
