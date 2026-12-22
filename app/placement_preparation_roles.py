from app.placement_documents import read_document


PROFILES = (
    {
        "id": "backend-developer",
        "label": "Backend Developer",
        "core": (
            "One backend language and framework. NxtPe and Technum Opus use Java and Spring Boot. DATAZIP accepts Go, Java, or Python.",
            "Design REST APIs with request validation, error handling, and clear response contracts.",
            "Use SQL and a relational database, with schema design and queries in PostgreSQL or MySQL.",
            "Use Git, test and debug backend code, and practice data structures and problem solving.",
        ),
        "good_to_have": (
            "Microservices and service boundaries, Docker, Kubernetes, CI/CD, and observability.",
            "Kafka, gRPC, streaming, and distributed systems for teams building data-intensive services.",
        ),
        "sources": (
            ("Technum Opus", "1KLE9I18FEtKNqszkC_jCQ==.htm", 17, 25),
            ("NxtPe", "LqTZr 3YkIQ6t3oTd1CRHw==.htm", 17, 34),
            ("DATAZIP", "cOi3snAZM1E__C8KSRlv3Q==.htm", 17, 37),
        ),
    },
    {
        "id": "devops-engineer",
        "label": "DevOps Engineer",
        "core": (
            "Linux administration and basic networking, including TCP/IP and DNS.",
            "Automate repeatable work with Bash, Python, or a scripting language appropriate to the environment.",
            "Use Git and build a CI/CD pipeline that tests and deploys a containerized application.",
            "Learn Docker and one cloud platform. Read logs, monitor service health, and troubleshoot deployment failures.",
        ),
        "good_to_have": (
            "Kubernetes and Helm for orchestration, Terraform or CloudFormation for infrastructure as code.",
            "Prometheus and Grafana for metrics, GitOps, and cloud-specific deployment tooling.",
        ),
        "sources": (
            ("Paytm", "hojs4_D7yR3fBDMMsnBaOg==.htm", 18, 28),
            ("Techextensor", "LvbwntqQ3e8Co7s4Yay8Ag==.htm", 28, 44),
            ("DATAZIP", "Jt3hNC66ld3zX6qiDj2Q1g==.htm", 66, 85),
        ),
    },
    {
        "id": "machine-learning-engineer",
        "label": "AI / Machine Learning Engineer",
        "core": (
            "Use Python to prepare data, train a model and evaluate its performance. GOLGIX also describes feature engineering and monitoring after deployment.",
            "Design an experiment and explain model failures. HyperVerge asks interns to test models against noisy, real-world inputs.",
            "Build a working ML project. Jocata asks for at least one project taking a model from inception to production readiness.",
        ),
        "good_to_have": (
            "Jocata calls experience training an open-source language model an advantage and familiarity with AWS, Azure or Google Cloud a plus.",
        ),
        "sources": (
            ("JOCATA", "zjycUx9MkHSdevu5MCLFsA==.htm", 17, 32),
            ("GOLGIX", "VG52NTCKyesLKGCJK8vwVA==.htm", 17, 30),
            ("HYPERVERGE", "VW4f79qbt4OcDkf2UjlIdg==.htm", 32, 39),
        ),
    },
    {
        "id": "sales-business-development",
        "label": "Sales & Business Development",
        "core": (
            "Research prospects, contact them through appropriate channels and follow up. Techmicra asks its BDEs to identify opportunities and understand client requirements.",
            "Track leads through the sales funnel. Innovaccer describes outbound calls, personalized emails, qualified leads and conversion reporting.",
            "Practice a discovery conversation and explain an offer in the customer's terms. Kraftshala measures education sales through enrolments and revenue.",
        ),
        "good_to_have": (
            "For enterprise prospecting practice, build a sample pipeline report. Innovaccer specifically asks for comfort with Excel or Google Sheets.",
        ),
        "sources": (
            ("TECHMICRA DATA SYSTEMS", "6KSdmRwcGutvDL4jwMTmWQ==.htm", 31, 40),
            ("INNOVACCER", "YjQKEjgx_5 Fjh2VC4tJHQ==.htm", 21, 37),
            ("KRAFTSHALA", "yvnAJMdkt0Qo2iUeVjMxOg==.htm", 31, 38),
        ),
    },
    {
        "id": "technical-sales-engineer",
        "label": "Technical Sales Engineer",
        "core": (
            "Lead technical discovery, demonstrate a product against a customer's needs and explain its return on investment.",
            "Prepare a proof of concept, answer technical objections and respond to requests for information or proposals.",
            "For Whatfix, practice explaining web product behavior using HTML, CSS and JavaScript. Its posting combines hands-on web knowledge with presentation skills.",
        ),
        "good_to_have": (
            "Whatfix expresses a preference for a B.Tech in Computer Science or IT.",
        ),
        "sources": (
            ("WHATFIX", "wdG_0xFAWArhQv4Jsrbmrw==.htm", 17, 35),
        ),
    },
)


def preparation_roles(catalogue):
    identities = {row["source_identity"]["filename"]: row["source_identity"]["sha256"]
                  for row in catalogue.notices.values()}
    roles = []
    for profile in PROFILES:
        evidence = []
        for company, filename, start, end in profile["sources"]:
            if filename not in identities:
                continue
            try:
                doc = read_document(catalogue.source_root / filename, catalogue.source_root)
            except (OSError, ValueError):
                continue
            lines = doc.text.splitlines()
            if doc.sha256 == identities[filename] and end <= len(lines):
                evidence.append({"company": company, "source_filename": filename,
                                 "start_line": start, "end_line": end,
                                 "quote": "\n".join(lines[start - 1:end])})
        if len(evidence) == len(profile["sources"]):
            roles.append({"id": profile["id"], "label": profile["label"], "core": profile["core"],
                          "good_to_have": profile["good_to_have"], "evidence": evidence})
    return roles
