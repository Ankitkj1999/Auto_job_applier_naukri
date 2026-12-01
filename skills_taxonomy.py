#!/usr/bin/env python3
"""
skills_taxonomy.py - Unified Technical Skill Taxonomy & Matcher
================================================================
Comprehensive, boundary-safe regular expression patterns for Data Engineering,
Data Science, Cloud Architecture, Big Data, Modern Data Stack, GenAI/LLMOps,
and Enterprise Data Integration tooling.

Used symmetrically across Naukri, LinkedIn, and Indeed data pipelines and query tools.
"""

import re
from collections import Counter
from typing import Dict, List, Optional, Tuple, Set

# Master Taxonomy Definitions with Boundary-Safe Regular Expressions
SKILL_TAXONOMY: Dict[str, Dict[str, re.Pattern]] = {
    "Programming Languages": {
        "Python": re.compile(r"\bpython\b", re.I),
        "SQL": re.compile(r"\b(sql|pl/?sql|t-?sql)\b", re.I),
        "Scala": re.compile(r"\bscala\b", re.I),
        "Java": re.compile(r"\b(java|core\s+java|j2ee)\b", re.I),
        "Bash / Shell": re.compile(r"\b(bash|shell(\s+script(?:ing)?)?|linux\s+script(?:ing)?)\b", re.I),
        "Go / Golang": re.compile(r"\b(golang|go\s+language)\b", re.I),
        "Rust": re.compile(r"\brust(\s+lang)?\b", re.I),
        "JavaScript / TypeScript": re.compile(r"\b(javascript|typescript|js)\b|\.ts\b", re.I),
        "R": re.compile(r"\b(r\s+language|r-programming)\b", re.I),
        "C / C++": re.compile(r"\b(c\+\+|cpp)\b", re.I),
    },
    "Cloud Platforms": {
        "AWS": re.compile(r"\b(aws|amazon\s+web\s+services)\b", re.I),
        "Azure": re.compile(r"\b(azure|microsoft\s+azure)\b", re.I),
        "GCP": re.compile(r"\b(gcp|google\s+cloud(\s+platform)?)\b", re.I),
    },
    "Warehouses & Lakehouse Platforms": {
        "Databricks": re.compile(r"\bdatabricks\b", re.I),
        "Snowflake": re.compile(r"\bsnowflake\b", re.I),
        "DBT": re.compile(r"\b(dbt|data\s+build\s+tool)\b", re.I),
        "Microsoft Fabric": re.compile(r"\b(microsoft\s+fabric|ms\s+fabric|\bfabric\b)\b", re.I),
        "Google BigQuery": re.compile(r"\b(bigquery|big\s+query)\b", re.I),
        "Amazon Redshift": re.compile(r"\b(redshift|amazon\s+redshift)\b", re.I),
        "Azure Synapse": re.compile(r"\b(synapse|azure\s+synapse)\b", re.I),
        "DuckDB": re.compile(r"\bduckdb\b", re.I),
        "ClickHouse": re.compile(r"\bclickhouse\b", re.I),
    },
    "Big Data & Distributed Processing": {
        "PySpark": re.compile(r"\bpyspark\b", re.I),
        "Spark (Apache Spark)": re.compile(r"\b(spark|apache\s+spark|pyspark)\b", re.I),
        "Pandas": re.compile(r"\bpandas\b", re.I),
        "Polars": re.compile(r"\bpolars\b", re.I),
        "NumPy": re.compile(r"\bnumpy\b", re.I),
        "Hadoop / Hive": re.compile(r"\b(hadoop|hive|hdfs|mapreduce)\b", re.I),
        "Apache Flink": re.compile(r"\b(flink|apache\s+flink)\b", re.I),
        "Trino / Presto": re.compile(r"\b(trino|presto)\b", re.I),
        "Dask": re.compile(r"\bdask\b", re.I),
    },
    "Orchestrations & Pipelines": {
        "Airflow": re.compile(r"\b(airflow|apache\s+airflow)\b", re.I),
        "ADF (Azure Data Factory)": re.compile(r"\b(adf|azure\s+data\s+factory)\b", re.I),
        "Dagster": re.compile(r"\bdagster\b", re.I),
        "Prefect": re.compile(r"\bprefect\b", re.I),
        "Apache NiFi": re.compile(r"\b(nifi|apache\s+nifi)\b", re.I),
        "Control-M": re.compile(r"\bcontrol-?m\b", re.I),
        "Luigi": re.compile(r"\bluigi\b", re.I),
    },
    "Data Modeling & Architecture": {
        "Data Modeling": re.compile(r"\bdata\s+model(ing)?\b", re.I),
        "Data Warehousing": re.compile(r"\b(data\s+warehous(e|ing)|dwh)\b", re.I),
        "Lakehouse Architecture": re.compile(r"\blakehouse(\s+architecture)?\b", re.I),
        "Data Lake": re.compile(r"\bdata\s+lake\b", re.I),
        "Star Schema / Kimball": re.compile(r"\b(star\s+schema|snowflake\s+schema|kimball|dimensional\s+model(ing)?)\b", re.I),
        "Medallion Architecture": re.compile(r"\b(medallion\s+architecture|bronze\s+silver\s+gold)\b", re.I),
        "ETL / ELT": re.compile(r"\b(etl|elt|data\s+pipelines?)\b", re.I),
    },
    "Open Table Formats": {
        "Delta Lake": re.compile(r"\b(delta\s+lake|delta\s+table)\b", re.I),
        "Apache Iceberg": re.compile(r"\b(iceberg|apache\s+iceberg)\b", re.I),
        "Apache Hudi": re.compile(r"\b(hudi|apache\s+hudi)\b", re.I),
    },
    "Streaming & Messaging": {
        "Apache Kafka": re.compile(r"\b(kafka|apache\s+kafka)\b", re.I),
        "AWS Kinesis": re.compile(r"\b(kinesis|aws\s+kinesis)\b", re.I),
        "RabbitMQ": re.compile(r"\brabbitmq\b", re.I),
        "Azure Event Hubs": re.compile(r"\b(event\s+hubs?|azure\s+event\s+hubs?)\b", re.I),
        "GCP Pub/Sub": re.compile(r"\b(pub\s*/?\s*sub|google\s+pub\s*/?\s*sub)\b", re.I),
        "Spark Streaming": re.compile(r"\bspark\s+streaming\b", re.I),
    },
    "NoSQL & In-Memory Databases": {
        "MongoDB": re.compile(r"\bmongo(db)?\b", re.I),
        "Redis": re.compile(r"\bredis\b", re.I),
        "Cassandra": re.compile(r"\b(cassandra|apache\s+cassandra)\b", re.I),
        "DynamoDB": re.compile(r"\b(dynamodb|dynamo\s*db)\b", re.I),
        "Elasticsearch / OpenSearch": re.compile(r"\b(elastic\s*search|opensearch)\b", re.I),
        "Neo4j / Graph DB": re.compile(r"\b(neo4j|graph\s*db)\b", re.I),
    },
    "Relational Databases": {
        "PostgreSQL": re.compile(r"\b(postgres(ql)?)\b", re.I),
        "MySQL": re.compile(r"\bmysql\b", re.I),
        "Oracle DB / PL-SQL": re.compile(r"\b(oracle(\s*db)?|pl/?sql)\b", re.I),
        "SQL Server / T-SQL": re.compile(r"\b(sql\s*server|mssql|t-?sql)\b", re.I),
    },
    "Data Integration, Ingestion & CDC": {
        "Informatica": re.compile(r"\binformatica\b", re.I),
        "Fivetran": re.compile(r"\bfivetran\b", re.I),
        "Airbyte": re.compile(r"\bairbyte\b", re.I),
        "Talend": re.compile(r"\btalend\b", re.I),
        "CDC / Debezium": re.compile(r"\b(cdc|change\s+data\s+capture|debezium)\b", re.I),
        "Kafka Connect": re.compile(r"\bkafka\s+connect\b", re.I),
    },
    "Data Governance, Quality & Catalog": {
        "Unity Catalog": re.compile(r"\bunity\s+catalog\b", re.I),
        "Data Quality (Great Expectations / Soda)": re.compile(r"\b(great\s+expectations|soda(\s*core)?|data\s+quality)\b", re.I),
        "Data Governance & Catalog (Collibra / Atlan / Alation)": re.compile(r"\b(data\s+governance|collibra|atlan|alation|apache\s+atlas)\b", re.I),
    },
    "GenAI, LLMs & Vector Data for DE": {
        "GenAI / LLMs": re.compile(r"\b(genai|generative\s+ai|llms?|large\s+language\s+models?)\b", re.I),
        "RAG (Retrieval-Augmented Generation)": re.compile(r"\b(rag|retrieval\s+augmented\s+generation)\b", re.I),
        "Vector Databases (Pinecone / Milvus / Chroma / Qdrant)": re.compile(r"\b(pinecone|milvus|chroma(db)?|qdrant|weaviate|vector\s*(db|database|search|embeddings?))\b", re.I),
        "LangChain / LlamaIndex": re.compile(r"\b(langchain|llamaindex)\b", re.I),
    },
    "Cloud Services & Serverless (Granular)": {
        "AWS Glue": re.compile(r"\b(aws\s+glue|glue)\b", re.I),
        "AWS EMR": re.compile(r"\b(aws\s+emr|emr)\b", re.I),
        "AWS Lambda": re.compile(r"\b(aws\s+lambda|lambda)\b", re.I),
        "AWS Athena": re.compile(r"\b(aws\s+athena|athena)\b", re.I),
        "Cloud Object Storage (S3 / ADLS / GCS)": re.compile(r"\b(s3|adls(\s*gen\s*2)?|gcs|google\s+cloud\s+storage|blob\s+storage)\b", re.I),
    },
    "APIs, Backend & Microservices": {
        "REST APIs / RESTful": re.compile(r"\b(rest\s*apis?|restful|rest\s+integration)\b", re.I),
        "FastAPI / Flask": re.compile(r"\b(fastapi|flask)\b", re.I),
        "GraphQL": re.compile(r"\bgraphql\b", re.I),
    },
    "Storage Formats & Serialization": {
        "Parquet / Avro / ORC": re.compile(r"\b(parquet|avro|\borc\b)\b", re.I),
    },
    "BI & Visualization": {
        "Power BI": re.compile(r"\b(power\s*bi|powerbi)\b", re.I),
        "Tableau": re.compile(r"\btableau\b", re.I),
        "Looker": re.compile(r"\blooker\b", re.I),
        "QuickSight": re.compile(r"\b(quicksight|amazon\s+quicksight)\b", re.I),
    },
    "DevOps, DataOps & Infrastructure": {
        "Git / GitHub": re.compile(r"\b(git|github|gitlab)\b", re.I),
        "CI/CD": re.compile(r"\b(ci/cd|ci-cd|continuous\s+integration)\b", re.I),
        "Docker": re.compile(r"\b(docker|container(?:s|ization)?)\b", re.I),
        "Kubernetes": re.compile(r"\b(k8s|kubernetes)\b", re.I),
        "Terraform": re.compile(r"\bterraform\b", re.I),
        "Linux / Unix": re.compile(r"\b(linux|unix)\b", re.I),
    },
}

# Inverted mapping: Skill Name -> Category Name
SKILL_TO_CATEGORY: Dict[str, str] = {}
for _cat, _skills in SKILL_TAXONOMY.items():
    for _skill in _skills:
        SKILL_TO_CATEGORY[_skill] = _cat


def extract_skills_from_text(text: Optional[str]) -> List[str]:
    """
    Scans input text against the master taxonomy and returns a sorted list of matched skill names.
    Fast, thread-safe, and boundary-checked.
    """
    if not text:
        return []
    text_clean = str(text)
    matched = set()
    for category, skills in SKILL_TAXONOMY.items():
        for skill_name, pattern in skills.items():
            if pattern.search(text_clean):
                matched.add(skill_name)
    return sorted(matched)


def extract_skills_by_category(text: Optional[str]) -> Dict[str, List[str]]:
    """
    Returns matched skills grouped by their taxonomy category.
    """
    if not text:
        return {}
    text_clean = str(text)
    categorized: Dict[str, List[str]] = {}
    for category, skills in SKILL_TAXONOMY.items():
        found = [s for s, pat in skills.items() if pat.search(text_clean)]
        if found:
            categorized[category] = sorted(found)
    return categorized


def get_taxonomy_categories() -> List[str]:
    """Returns all category names in taxonomy order."""
    return list(SKILL_TAXONOMY.keys())


def get_all_skills() -> List[str]:
    """Returns flat list of all skills defined across all categories."""
    return sorted(SKILL_TO_CATEGORY.keys())


def get_category_for_skill(skill_name: str) -> Optional[str]:
    """Returns the category for a given skill name."""
    return SKILL_TO_CATEGORY.get(skill_name)


def discover_unmapped_terms(texts: List[str], min_freq: int = 5, top_n: int = 40) -> List[Tuple[str, int]]:
    """
    Intelligent Market Discovery Engine:
    Mines unmapped 1-gram and 2-gram technical keywords from raw job texts,
    preventing confirmation bias and surfacing newly emerging industry requirements.
    """
    known = {s.lower() for s in SKILL_TO_CATEGORY.keys()}
    stopwords = {
        'and', 'or', 'the', 'in', 'of', 'for', 'to', 'with', 'a', 'an', 'at', 'on', 'by', 'as', 'is', 'are',
        'you', 'your', 'have', 'do', 'how', 'many', 'years', 'work', 'experience', 'what', 'level', 'which',
        'following', 'degree', 'title', 'company', 'dates', 'employment', 'description', 'last', 'first', 'name',
        'engineer', 'developer', 'senior', 'sr', 'lead', 'lead/sr', 'junior', 'jr', 'manager', 'specialist',
        'consultant', 'associate', 'data', 'software', 'delhi', 'noida', 'gurugram', 'bengaluru', 'pune',
        'mumbai', 'hyderabad', 'chennai', 'india', 'remote', 'hybrid', 'urgent', 'immediately', 'comfortable',
        'location', 'job', 'role', 'status', 'position', 'onsite', 'commute', 'enter', 'current', 'expected',
        'ctc', 'inr', 'lpa', 'notice', 'period', 'days', 'relevant', 'total', 'please', 'full', 'time',
        'part', 'client', 'leading', 'apply', 'applied', 'profile', 'questions', 'question', 'attended', 'school',
        'major', 'field', 'study', 'education', 'completed', 'bachelor', 'master', 'proficient', 'proficiency',
        'strong', 'good', 'understanding', 'knowledge', 'proven', 'demonstrated', 'ability', 'hands-on', 'hands',
        'must', 'can', 'will', 'this', 'that', 'from', 'into', 'about', 'across', 'using', 'build', 'building'
    }

    candidates = Counter()
    for text in texts:
        if not text:
            continue
        words = re.findall(r'[a-zA-Z0-9\+#\.]+', str(text).lower())
        clean = [w for w in words if len(w) > 1 and w not in stopwords and not w.isdigit()]
        
        # 1-grams
        for w in clean:
            if len(w) > 2 and w not in known and w not in stopwords:
                candidates[w] += 1
                
        # 2-grams
        for i in range(len(clean) - 1):
            bg = f"{clean[i]} {clean[i+1]}"
            if bg not in known and clean[i] not in stopwords and clean[i+1] not in stopwords:
                candidates[bg] += 1

    return [(term, cnt) for term, cnt in candidates.most_common(top_n) if cnt >= min_freq]
