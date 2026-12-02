"""AI/ML specialties defined by the work described in placement notices."""

import re


SPECIALTIES = (
    (
        "applied-ai", "Applied AI Engineer",
        "Integrate AI models into existing products and ship the resulting features.",
        re.compile(r"\b(?:ai product engineer|ai builder|ai fde|forward deployed engineer|ai development engineer|ai software development engineer|ai development)\b", re.I),
        re.compile(r"\b(?:integrat\w* (?:ai capabilities|external ai services|ai models|ai into)|ai.powered (?:features|systems)|ai (?:capabilities|solutions) into)\b", re.I),
        (
            ("python", "Python and application development", r"python|fastapi|flask"),
            ("integration", "Model APIs and application integration", r"llm apis?|model apis?|ai services|inference endpoints?|integrat\w* (?:ai capabilities|ai models|external ai services|llms?)"),
            ("evaluation", "AI output evaluation and regression testing", r"evaluation (?:frameworks?|suites?|results)|evaluate model outputs?|regression benchmarks?|evals"),
            ("delivery", "Deploying and monitoring AI features", r"deploy\w* (?:ai|models?|services)|observability|latency monitoring"),
        ),
        ("Microsoft Learn · Developing AI apps and agents",
         "https://learn.microsoft.com/en-gb/credentials/certifications/resources/study-guides/ai-103",
         ("Select and integrate model services into applications", "Evaluate quality, relevance, and safety", "Monitor latency, cost, and service behavior")),
    ),
    (
        "rag", "Generative AI / LLM & RAG Engineer",
        "Build applications that retrieve relevant documents and ground LLM responses in them.",
        re.compile(r"\b(?:rag specialist|generative ai engineer|gen ?ai developer|generative ai intern)\b", re.I),
        re.compile(r"\b(?:rag (?:pipelines?|architecture|workflows?|systems?)|retrieval.augmented generation|vector search|retrieval evaluation)\b", re.I),
        (
            ("llm", "LLM APIs and prompt design", r"llm apis?|prompt engineer\w*|prompt strategies|model providers"),
            ("ingestion", "Document ingestion and chunking", r"chunking|document ingestion|context window"),
            ("retrieval", "Embeddings, vector databases, and semantic retrieval", r"embeddings?|vector (?:databases?|search|stores?)|semantic search|pgvector|pinecone|qdrant"),
            ("rag", "RAG pipelines and orchestration", r"rag (?:pipelines?|architecture|workflows?|systems?)|retrieval.augmented generation|llamaindex|langchain"),
            ("eval", "Retrieval and answer evaluation", r"retrieval (?:evaluation|accuracy|metrics)|grounding|groundedness|hallucination|output quality evaluation"),
        ),
        ("Microsoft Learn · RAG evaluation and monitoring",
         "https://learn.microsoft.com/en-us/azure/databricks/agents/tutorials/ai-cookbook/fundamentals-evaluation-monitoring-rag",
         ("Evaluate retrieval and answer generation independently", "Use relevance and groundedness to diagnose low-quality answers", "Monitor RAG behavior after deployment")),
    ),
    (
        "agents", "AI Agent Engineer",
        "Build workflows where models plan steps, call tools, and recover from failures.",
        re.compile(r"\b(?:ai agents? developer|agentic ai (?:developer|platform)|ai and agents innovation)\b", re.I),
        re.compile(r"\b(?:multi.agent (?:systems?|workflows?|solutions?)|agent planning|agentic workflows?|tool/function calling|tool calling|function calling)\b", re.I),
        (
            ("tools", "Tool calling and structured outputs", r"tool[ /]function calling|function[ /]tool calling|tool calling|function calling|structured outputs|callable agent tools"),
            ("workflow", "Planning, multi-step workflows, and orchestration", r"agent planning|multi.step workflows?|multi.agent|agentic workflows?|langgraph|crewai|autogen"),
            ("state", "State, context, and error recovery", r"state management|context management|error recovery|human intervention|human.in.the.loop"),
            ("apis", "Python and API integration", r"python|rest apis?|backend apis?|external apis?"),
            ("eval", "Agent evaluation and reliability", r"agent success rates?|evaluation harness\w*|agent performance|evaluate agent\w*|agent decisions"),
        ),
        ("Microsoft Learn · AI agent design",
         "https://learn.microsoft.com/en-gb/credentials/certifications/resources/study-guides/ai-103",
         ("Define tool schemas, memory, and conversation state", "Integrate APIs and knowledge stores", "Evaluate tool execution and configure safeguards or human approvals")),
    ),
    (
        "nlp", "NLP Engineer",
        "Build language systems for classification, extraction, and summarization.",
        re.compile(r"\b(?:nlp (?:engineer|intern)|machine learning\s*/\s*nlp|applied nlp)\b", re.I),
        re.compile(r"\b(?:intent extraction|sentiment analysis|text classification|indic language nlp|named entity recognition|tokenization)\b", re.I),
        (
            ("text", "Text processing and tokenization", r"tokeniz\w*|text preprocess\w*|text cleaning|code.switch\w*"),
            ("tasks", "Text classification, information extraction, or summarization", r"text classification|intent extraction|sentiment analysis|information extraction|summari[sz]\w*|named entity recognition"),
            ("transformers", "Transformers and Hugging Face", r"transformer models?|hugging face|attention"),
            ("adaptation", "Fine-tuning and model evaluation", r"fine.tun\w*|lora|peft|evaluation methodology|evaluate models?"),
        ),
        ("Hugging Face · Transformers and NLP tasks",
         "https://huggingface.co/learn/llm-course/en/chapter7/2",
         ("Align labels with tokenized text for entity extraction", "Fine-tune and evaluate text models with task-specific metrics", "Understand the roles of tokenizers, datasets, and pretrained models")),
    ),
    (
        "voice", "Speech & Voice AI Engineer",
        "Build transcription or speech-to-speech products that handle real audio and live conversations.",
        re.compile(r"\b(?:voice agent developer|speech (?:ai )?engineer|applied nlp, speech)\b", re.I),
        re.compile(r"\b(?:speech.to.text|text.to.speech|speaker diarization|voice (?:calling )?agents?|automatic speech recognition)\b", re.I),
        (
            ("asr", "Speech recognition and transcription", r"speech.to.text|automatic speech recognition|asr|whisper|transcription"),
            ("tts", "Speech synthesis and conversational voice agents", r"text.to.speech|tts|voice (?:calling )?agents?|interruption handling"),
            ("audio", "Speaker diarization and audio processing", r"diarization|audio (?:processing|segmentation)|word.level alignment|source separation|speaker embeddings"),
            ("realtime", "Real-time integration and latency", r"websockets?|webrtc|low.latency|live calls?|sip|latency monitoring"),
        ),
        ("Hugging Face · Audio Course",
         "https://huggingface.co/learn/audio-course/en/chapter0/introduction",
         ("Prepare audio inputs for speech models", "Fine-tune speech recognition and measure word error rate", "Use text-to-speech models to generate audio")),
    ),
    (
        "vision", "Computer Vision Engineer",
        "Train or adapt models that interpret images and video.",
        re.compile(r"\b(?:computer vision (?:engineer|intern)|vision engineer)\b", re.I),
        re.compile(r"\b(?:object detection|pose estimation|opencv|vision language models?|vision.language models?|image (?:classification|segmentation))\b", re.I),
        (
            ("image-processing", "Image processing with Python and OpenCV", r"opencv|image processing|image augmentation"),
            ("detection", "Object detection, segmentation, and tracking", r"object detection|pose estimation|image segmentation|vision tasks such as.{0,86}tracking|yolo"),
            ("vision-models", "Training or adapting neural networks for vision", r"vision.language models?|pytorch|tensorflow|deep learning to computer vision"),
            ("evaluation", "Accuracy and inference performance", r"evaluation benchmarks?|inference (?:speed|cost|latency)|mean average precision|model (?:accuracy|performance)"),
        ),
        ("Ultralytics · Object detection",
         "https://docs.ultralytics.com/tasks/detect",
         ("Train and validate detectors on labelled images", "Interpret bounding boxes and detection confidence", "Evaluate mean average precision and inference speed")),
    ),
    (
        "ml", "Machine Learning Engineer",
        "Train, validate, and deploy predictive models with reproducible data and experiments.",
        re.compile(r"\b(?:machine learning engineer(?:ing)?|ml engineer|machine learning intern)\b", re.I),
        re.compile(r"\b(?:supervised (?:and unsupervised )?learning|feature engineering|cross.validation|train(?:ing)? (?:machine learning |ml )?models?)\b", re.I),
        (
            ("python", "Python, pandas, NumPy, and ML libraries", r"python|pandas|numpy|scikit.learn"),
            ("features", "Data preparation and feature engineering", r"data preprocess\w*|data clean\w*|feature (?:engineering|creation|extraction)"),
            ("training", "Model selection and training", r"supervised learning|unsupervised learning|traditional algorithms|model training|train(?:ing)? (?:machine learning |ml )?models?"),
            ("evaluation", "Validation, evaluation metrics, and tuning", r"cross.validation|hyperparameter\w*|model evaluation|evaluat\w* models?|evaluation metrics|train and validation"),
            ("delivery", "Model inference and deployment", r"model deployment|model serving|deploy(?:ing)? (?:ml |ai )?models?|inference endpoints?"),
        ),
        ("AWS · Machine Learning Engineer Guide",
         "https://docs.aws.amazon.com/aws-certification/latest/machine-learning-engineer-associate-02/",
         ("Prepare and validate training data", "Choose models, tune parameters, and analyze results", "Deploy endpoints and monitor models in production")),
    ),
    (
        "mlops", "MLOps Engineer",
        "Automate how models are deployed, versioned, and monitored in production.",
        re.compile(r"\b(?:mlops|ai.ops engineers?|ai infrastructure engineer)\b", re.I),
        re.compile(r"\b(?:model deployment pipelines?|model drift|model registr(?:y|ies)|ml lifecycle management|containerized ml deployments|monitor (?:deployed ai systems|model performance))\b", re.I),
        (
            ("delivery", "Model deployment and automated pipelines", r"model deployment pipelines?|ml lifecycle management|mlops|ci\s*/\s*cd|gitlab ci"),
            ("containers", "Containers, Kubernetes, and cloud infrastructure", r"docker|kubernetes|containeriz\w*|sagemaker|azure machine learning"),
            ("lifecycle", "Model lifecycle, versioning, and experiment tracking", r"model versions?|ml lifecycle management|model registr(?:y|ies)|experiment tracking|mlflow|model versioning"),
            ("monitoring", "Model monitoring, logging, and drift detection", r"model drift|detect drift|monitor\w* (?:deployed ai systems|model performance)|model monitoring|quality dashboards|observability"),
        ),
        ("Microsoft Learn · Operationalizing ML and GenAI",
         "https://learn.microsoft.com/en-us/credentials/certifications/resources/study-guides/ai-300",
         ("Track experiments and register versioned models", "Automate deployment to endpoints", "Monitor model behavior and alert on degradation")),
    ),
)


def specialty_sources(roles, ai_role_ids, title_pattern, work_pattern):
    """Match a specific title or evidence of the work in a role-attributed JD."""
    matches = []
    for role in roles.values():
        if role["id"] not in ai_role_ids and not title_pattern.search(role["label"]):
            # MLOps work also appears in roles with Data Science in the title.
            if not re.search(r"\bdata scien(?:ce|tist)\w*\b", role["label"], re.I):
                continue
        explicit_title = title_pattern.search(role["label"])
        sources = [
            source for source in role["sources"]
            if explicit_title or work_pattern.search("\n".join([*source["skills"], source["profile"]]))
        ]
        if sources:
            matches.append({**role, "sources": sources})
    return matches
