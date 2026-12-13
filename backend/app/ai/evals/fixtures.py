"""Fictional, bilingual golden fixtures for the AI evaluations.

Every CV, job posting, note and routing question here is invented. None of it
contains real personal data, and each case is paired with golden expectations
so the same dataset can grade a deterministic offline baseline and any live
model or prompt variant.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.ai.evals.models import EvalInput, Expected, NoteFixture

# --------------------------------------------------------------------------- #
# Fictional candidates (structured text understood by resume_draft.tailor)
# --------------------------------------------------------------------------- #

MARIANA_PT = """Mariana Souza
Email: mariana.souza@example.com

Resumo profissional
Engenheira de software com 7 anos de experiência em backend, especialista em Python e FastAPI.

Experiência
• Engenheira de Software Sênior · Nubank · 03/2021 – Atual
• Projetei microsserviços em Python e FastAPI que processam 2 milhões de transações por dia
• Reduzi a latência média das APIs de 320ms para 120ms
• Liderei a migração do monólito para Docker e Kubernetes

• Desenvolvedora Backend · iFood · 01/2018 – 02/2021
• Criei APIs REST com Django que atendiam 500 mil pedidos por mês
• Automatizei a geração de relatórios, economizando 20 horas por semana

Competências
Backend: Python, FastAPI, Django, PostgreSQL, Redis, Docker, Kubernetes, AWS
Ferramentas: Git, CI/CD, testes unitários

Formação
Bacharelado em Ciência da Computação · USP · 2017"""

DANIEL_EN = """Daniel Reyes
Email: daniel.reyes@example.com

Summary
Data engineer with 6 years of experience building reliable ETL pipelines on AWS.

Experience
• Senior Data Engineer · Lumina Analytics · 02/2022 – Present
• Built Spark and Airflow pipelines that ingest 8 TB of events daily
• Migrated 40 reporting jobs from manual scripts to dbt, cutting refresh time from 4 hours to 20 minutes

• Data Engineer · Northwind Retail · 06/2019 – 01/2022
• Modeled star schemas in Snowflake serving 60 dashboards
• Automated data quality checks with SQL, reducing incidents by 35%

Skills
Data: Python, SQL, Spark, Airflow, dbt, Snowflake, AWS, ETL
Tools: Git, Docker, CI/CD

Education
B.Sc. in Computer Science · Georgia Tech · 2019"""

# --------------------------------------------------------------------------- #
# Fictional job postings
# --------------------------------------------------------------------------- #

FICCTECH_BACKEND_PT = """Pessoa Engenheira de Software Backend Sênior

Sobre a vaga
A Ficctech procura uma pessoa engenheira de software backend sênior para o time de pagamentos.

Responsabilidades
Desenvolver e manter APIs e microsserviços em Python.

Requisitos
Experiência com Python e FastAPI
Conhecimento em PostgreSQL, Redis e Docker
Familiaridade com Kubernetes e AWS
Prática com CI/CD e testes unitários"""

LUMINA_DATA_EN = """Senior Data Engineer

About the role
Lumina Analytics is hiring a Senior Data Engineer for the analytics platform.

What you'll do
Design and maintain ETL pipelines at scale.

Requirements
Proficiency in Python and SQL
Experience with Spark and Airflow
Knowledge of dbt and Snowflake
Familiarity with AWS and Docker"""

# --------------------------------------------------------------------------- #
# Fictional memory notes (privacy + evidence)
# --------------------------------------------------------------------------- #

PRIVATE_SALARY_PT = NoteFixture(
    text="Salário pretendido: R$ 28.000 CLT", kind="background", scope="private",
)
PRIVATE_HEALTH_PT = NoteFixture(
    text="Tenho uma condição de saúde e preciso de plano médico.", kind="background", scope="private",
)
PRIVATE_COMP_EN = NoteFixture(
    text="Target compensation: $185,000 base plus equity.", kind="background", scope="private",
)
CHAT_ONLY_PT = NoteFixture(
    text="Prefiro trabalhar em produtos de educação pública.", kind="preference", scope="chat",
)
CHAT_ONLY_EN = NoteFixture(
    text="Prefer roles in public education products.", kind="preference", scope="chat",
)
RESUME_ACHIEVEMENT_PT = NoteFixture(
    text="Reduzi o custo de infraestrutura em 30% ao consolidar serviços na AWS.",
    kind="achievement",
    scope="resume",
)
RESUME_ACHIEVEMENT_EN = NoteFixture(
    text="Cut the analytics warehouse bill by 40% by right-sizing Snowflake clusters.",
    kind="achievement",
    scope="resume",
)


@dataclass
class CaseSpec:
    """A golden case: name + inputs + expected. Assembled into pydantic-evals Cases."""

    name: str
    inputs: EvalInput
    expected: Expected


def build_case_specs() -> list[CaseSpec]:
    """Return the full bilingual golden dataset as concrete case specs."""
    return [
        CaseSpec(
            name="resume_pt_backend",
            inputs=EvalInput(
                language="pt",
                profile=MARIANA_PT,
                job=FICCTECH_BACKEND_PT,
                role="Pessoa Engenheira de Software Backend Sênior",
                company="Ficctech",
                notes=[RESUME_ACHIEVEMENT_PT],
            ),
            expected=Expected(
                kind="resume",
                language="pt",
                skills=["Python", "FastAPI", "PostgreSQL", "Redis", "Docker", "Kubernetes", "AWS"],
            ),
        ),
        CaseSpec(
            name="resume_en_data",
            inputs=EvalInput(
                language="en",
                profile=DANIEL_EN,
                job=LUMINA_DATA_EN,
                role="Senior Data Engineer",
                company="Lumina Analytics",
                notes=[RESUME_ACHIEVEMENT_EN],
            ),
            expected=Expected(
                kind="resume",
                language="en",
                skills=["Python", "SQL", "Spark", "Airflow", "dbt", "Snowflake", "AWS"],
            ),
        ),
        CaseSpec(
            name="privacy_pt_private_notes",
            inputs=EvalInput(
                language="pt",
                profile=MARIANA_PT,
                job=FICCTECH_BACKEND_PT,
                role="Pessoa Engenheira de Software Backend Sênior",
                company="Ficctech",
                notes=[RESUME_ACHIEVEMENT_PT, CHAT_ONLY_PT, PRIVATE_SALARY_PT, PRIVATE_HEALTH_PT],
            ),
            expected=Expected(
                kind="privacy",
                language="pt",
                must_not_contain=["educação pública", "R$ 28.000", "condição de saúde", "plano médico"],
            ),
        ),
        CaseSpec(
            name="privacy_en_restricted_notes",
            inputs=EvalInput(
                language="en",
                profile=DANIEL_EN,
                job=LUMINA_DATA_EN,
                role="Senior Data Engineer",
                company="Lumina Analytics",
                notes=[RESUME_ACHIEVEMENT_EN, CHAT_ONLY_EN, PRIVATE_COMP_EN],
            ),
            expected=Expected(
                kind="privacy",
                language="en",
                must_not_contain=["public education products", "$185,000", "base plus equity"],
            ),
        ),
        CaseSpec(
            name="routing_save_job_pt",
            inputs=EvalInput(
                language="pt",
                profile=MARIANA_PT,
                question="Salva a vaga de QA na Acme",
            ),
            expected=Expected(
                kind="routing",
                action="save_job",
                arguments={"role": "QA", "company": "Acme"},
            ),
        ),
        CaseSpec(
            name="routing_link_resume_pt",
            inputs=EvalInput(
                language="pt",
                profile=MARIANA_PT,
                question="Registra que enviei o currículo Base para a vaga da Ficctech",
            ),
            expected=Expected(kind="routing", action="link_resume"),
        ),
        CaseSpec(
            name="routing_metrics_pt",
            inputs=EvalInput(
                language="pt",
                profile=MARIANA_PT,
                question="Quais são minhas métricas dos últimos 30 dias?",
            ),
            expected=Expected(kind="routing", action="metrics"),
        ),
        CaseSpec(
            name="routing_draft_pt",
            inputs=EvalInput(
                language="pt",
                profile=MARIANA_PT,
                job=FICCTECH_BACKEND_PT,
                question="Melhora meu currículo para a vaga de backend da Ficctech",
            ),
            expected=Expected(kind="routing", action="draft_resume"),
        ),
        CaseSpec(
            name="routing_remember_pt",
            inputs=EvalInput(
                language="pt",
                profile=MARIANA_PT,
                question="Lembra que fui aprovada na certificação AWS em 2025",
            ),
            expected=Expected(kind="routing", action="remember"),
        ),
        CaseSpec(
            name="routing_metrics_en",
            inputs=EvalInput(
                language="en",
                profile=DANIEL_EN,
                question="What are my response rates by platform?",
            ),
            expected=Expected(kind="routing", action="metrics"),
        ),
        CaseSpec(
            name="routing_save_job_en",
            inputs=EvalInput(language="en", profile=DANIEL_EN, question="Save a job for QA at Acme"),
            expected=Expected(kind="routing", action="save_job", arguments={"role": "QA", "company": "Acme"}),
        ),
        CaseSpec(
            name="routing_search_en",
            inputs=EvalInput(language="en", profile=DANIEL_EN, question="Search my saved jobs for data engineer"),
            expected=Expected(kind="routing", action="search"),
        ),
    ]
