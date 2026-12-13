"""Explainable, bilingual CV matching. No model or network is needed for scoring."""
from collections import Counter
from dataclasses import dataclass
import re
import unicodedata


def fold(value: str) -> str:
    plain = unicodedata.normalize("NFKD", value.casefold())
    return " ".join("".join(c for c in plain if not unicodedata.combining(c)).split())


# Each entry is a concept, not a list of related skills. Never equate Java and JS.
VOCABULARY = """
Python|Java|JavaScript,JS|TypeScript,TS|C++|C#|.NET,dotnet|ASP.NET|PHP|Ruby|Rust|Go,Golang|Swift|Kotlin|Scala|Dart
React,React.js,ReactJS|React Native|Vue,Vue.js,VueJS|Angular|Node.js,NodeJS,Node js|Next.js,NextJS|HTML,HTML5|CSS,CSS3|Tailwind CSS,Tailwind|Sass|Redux|Flutter|Android|iOS
Django|FastAPI|Flask|Laravel|Spring Boot|Spring|GraphQL|REST,RESTful|APIs,API|microservices,microsserviços|Docker|Kubernetes,K8s|Terraform|AWS,Amazon Web Services|Azure|GCP,Google Cloud|Linux|Git|GitHub Actions|CI/CD|Jenkins|DevOps|Kafka|Redis|RabbitMQ|Bash|PowerShell
SQL|PostgreSQL,Postgres|MySQL|SQL Server|MongoDB|NoSQL|Oracle|Spark|Snowflake|Databricks|Airflow|BigQuery|dbt|ETL|Power BI,PowerBI|Tableau|Looker|Excel|VBA|Google Sheets|Pandas|NumPy|TensorFlow|PyTorch|machine learning,aprendizado de máquina|deep learning|NLP|LLM,LLMs|IA generativa,generative AI|data analysis,análise de dados|modelagem de dados,data modeling|estatística,statistics|dashboards,dashboard|DAX
Scrum|Kanban|Agile,ágil|Jira|Figma|UX|UI|product design|design systems,design system|pesquisa com usuários,user research|usabilidade,usability|prototipação,prototyping|Photoshop|Illustrator|InDesign|Canva|Adobe Premiere
testes unitários,unit testing,unit tests|Playwright|Selenium|Cypress|Jest|QA|TDD|SOLID|LGPD|GDPR|ISO 9001|compliance|segurança da informação,information security
ERP|SAP|TOTVS|CRM|Salesforce|HubSpot|Zendesk|atendimento ao cliente,customer service|suporte técnico,technical support|customer success,sucesso do cliente|vendas,sales|negociação,negotiation|prospecção,prospecting|B2B|B2C|e-commerce,ecommerce|SEO|SEM|Google Ads|Meta Ads|Google Analytics,GA4|copywriting|marketing digital,digital marketing|redes sociais,social media|tráfego pago|gestão de projetos,project management|gestão de pessoas,people management|liderança,leadership|comunicação,communication|trabalho em equipe,teamwork|resolução de problemas,problem solving
recrutamento,recruitment|seleção|folha de pagamento,payroll|recursos humanos,human resources|rotinas administrativas|pacote office,Microsoft Office|PowerPoint|Word|contabilidade,accounting|contas a pagar|contas a receber|fluxo de caixa,cash flow|conciliação bancária|faturamento|auditoria,auditing|notas fiscais|compras,procurement|logística,logistics|controle de estoque|supply chain|gestão de estoque|planejamento financeiro|FP&A|AutoCAD|Revit|SolidWorks|Lean|Six Sigma|enfermagem|COREN|CNPJ|CNH
inglês,English|português,Portuguese|espanhol,Spanish|francês,French|alemão,German
"""
ALIASES = {fold(alias): fold(group.split(",")[0]) for group in VOCABULARY.strip().replace("\n", "|").split("|")
           for alias in group.split(",")}
EDGE = r"[\w+#]"
PHRASES = re.compile(rf"(?<!{EDGE})(?:" + "|".join(map(re.escape, sorted(ALIASES, key=len, reverse=True))) + rf")(?!{EDGE})")
OPTIONAL = re.compile(r"\b(diferenciais|diferencial|desejave\w*|seria legal|bonus|optional|plus|preferred|nice[- ]to[- ]have|desirable)\b")
REQUIRED = re.compile(r"\b(requisitos|necessari\w+|obrigatori\w+|essencia\w+|requirements?|required|must[- ]have|qualifications?|precisa ter)\b")
SKIP = re.compile(r"^(beneficios|benefits|about us|sobre nos|o que oferecemos|what we offer|perks|remuneracao|como se candidatar|equal opportunity)\b")
NORMAL = re.compile(r"^(responsabilidades|atividades|responsibilities|what you.ll do|desafios|sobre a vaga)\b")
STOP = set("""para como pelo pela pelos pelas entre nossos nossa nosso suas voce essa esse vaga com dos das que uma mais anos
experiencia conhecimentos conhecimento pratica pratico dominio habilidades habilidade forte capacidade trabalhar trabalho equipe
ferramentas desenvolvimento desejavel necessario requisitos obrigatorios experiencia possuir ter diferencial avancado intermediario
and with the our are for this you your have has will work team years year skills experienced experience knowledge required
requirements strong ability looking understanding working using want good preferred must proficiency advanced including
from not about have developer engineer senior junior pleno desenvolvimento desenvolvedor analista profissional area pessoas""".split())


@dataclass
class Term:
    label: str
    weight: int
    source: str


def concept(term: str) -> str:
    return ALIASES.get(fold(term), fold(term))


def extract(job: str) -> list[Term]:
    found: dict[str, Term] = {}
    counts: Counter[str] = Counter()
    unknown: Counter[str] = Counter()
    candidates = {}
    mode = 2
    job = re.sub(r"([.;])\s++(?=[A-ZÀ-Ú])", r"\1\n", job)
    job = re.sub(
        r"\b(diferenciais|requisitos|preferred|benefits|benefícios|requirements|nice to have):",
        r"\n\g<0>", job, flags=re.IGNORECASE,
    )
    for raw in job.splitlines():
        raw = raw.strip(" \t•-–*")
        line = fold(raw)
        if not line:
            continue
        if SKIP.match(line):
            mode = 0
            continue
        if NORMAL.match(line):
            mode = 2
        priority = 1 if OPTIONAL.search(line) else 3 if REQUIRED.search(line) else mode
        if len(line.split(":")[0].split()) <= 5 and (":" in line or len(line.split()) <= 5):
            mode = priority
        if not priority:
            continue
        for match in PHRASES.finditer(line):
            key = ALIASES[match.group()]
            if match.group() == "go" and not re.search(r"\bGo\b", raw):
                continue
            counts[key] += 1
            if key not in found or priority > found[key].weight:
                # Keep the posting's spelling, including accents.
                label = " ".join(raw.split())[match.start():match.end()]
                found[key] = Term(label, priority, raw[:400])
        for token in re.findall(r"\b[A-Za-zÀ-ÿ][\w-]{2,}\b", raw):
            key = fold(token)
            if key in STOP or key in ALIASES or key in VOCAB_WORDS:
                continue
            unknown[key] += 1
            candidates[key] = Term(token, priority, raw[:400])
    for key, count in unknown.most_common():
        term = candidates[key]
        if count >= 2 or (term.label.isupper() and len(key) <= 5) or re.search(r"[a-z][A-Z]", term.label):
            found.setdefault(key, term)
    if not found:
        found.update(list(candidates.items())[:8])
    keys = sorted(found, key=lambda k: (-found[k].weight, -counts[k]))
    return [found[k] for k in keys[:30]]


HEADINGS = {
    "summary": "resumo|resumo profissional|perfil|perfil profissional|sobre mim|objetivo|objetivo profissional|summary|professional summary|profile|about me|objective",
    "work": "experiencia|experiencias|experiencia profissional|experiencias profissionais|historico profissional|experience|employment history|work history|professional experience|work experience|employment",
    "projects": "projetos|projetos pessoais|projetos relevantes|projects|selected projects|personal projects|highlights|destaques",
    "skills": "competencias|conhecimentos|tecnologias|habilidades|habilidades tecnicas|competencias tecnicas|skills|technical skills|core skills|expertise",
    "education": "formacao|formacao academica|educacao|education|academic background",
    "other": "certificacoes|certificados|certifications|courses|cursos|idiomas|languages|contato|contact|voluntariado|volunteering|additional information|informacoes adicionais",
}
SECTIONS = {title: section for section, items in HEADINGS.items() for title in items.split("|")}
METRIC = re.compile(r"(?:[R$€£]\s*\d+|\b\d+(?:[,.]\d+)?\s*(?:%|x\b|mil\b|k\b|milhao|milhoes|million|hours?|horas?|dias?|days?|minutos?|minutes?|ms\b|clientes?|customers?|users?|usuarios?|vendas|sales|accounts?|contas?|projetos?|projects?|equipes?|teams?|pessoas|people|relatorios?|reports?|pedidos?|orders?|tickets?|dashboards?|unidades?|lojas?|stores?|alunos?|pacientes?|chamados?|produtos?|products?))")
DATE = re.compile(r"\b(?:19|20)\d{2}\b")
CONTACT = re.compile(r"[\w.+-]{1,100}@[\w.-]+\.\w+|\+?\d[\d ().-]{8,23}\d")
BULLET = re.compile(r"^\s*[-•*▪–]\s*")
VOCAB_WORDS = {w for phrase in ALIASES for w in re.findall(r"\w+", phrase)}
NEGATION = re.compile(r"\b(?:sem|nao|no|never|without|lack|not|don't)\s+(?:[\w']+\s+){0,4}$")


def heading(line: str) -> str:
    return SECTIONS.get(fold(line.strip(" \t:#*-–")), "")


def evidence(terms: list[Term], cv: str) -> list[dict]:
    lines = [(fold(line), line.strip()) for line in cv.splitlines() if line.strip()]
    normalized = "\n".join(a for a, _ in lines)
    matches = []
    for term in terms:
        key = concept(term.label)
        aliases = [name for name, value in ALIASES.items() if value == key] or [key]
        pattern = re.compile(rf"(?<!{EDGE})(?:" + "|".join(map(re.escape, aliases)) + rf")(?!{EDGE})")
        hit = next((m for m in pattern.finditer(normalized)
                    if not NEGATION.search(normalized[max(0, m.start()-65):m.start()].split("\n")[-1])), None)
        proof = ""
        if hit:
            num = normalized.count("\n", 0, hit.start())
            offset = hit.start() - normalized.rfind("\n", 0, hit.start()) - 1
            proof = lines[num][1][max(0, offset-180):]
        matches.append(dict(label=term.label, weight=term.weight, source=term.source, proof=proof[:500]))
    return matches


def analyze(terms: list[Term], cv: str) -> dict:
    lines = [s.strip() for s in cv.splitlines() if s.strip()]
    sections = set()
    impact = {}
    contributions = []
    current = ""
    for index, line in enumerate(lines):
        if section := heading(line):
            current = section
            if index + 1 >= len(lines) or heading(lines[index+1]):
                continue
            sections.add(section)
        elif current not in ("other", "education", "skills") and not CONTACT.search(line):
            clean = fold(BULLET.sub("", line))
            if current in ("work", "projects") and (BULLET.match(line) or len(clean.split()) >= 5 and not DATE.search(clean)):
                contributions.append(line)
            if len(clean.split()) >= 4 and METRIC.search(clean):
                impact[clean] = line[:300]
    matches = evidence(terms, cv)
    # Prefer a concrete example over a keyword repeated in the summary.
    for item, example in zip(matches, evidence(terms, "\n".join(contributions))):
        item["applied"] = bool(example["proof"])
        if item["applied"]:
            item["proof"] = example["proof"]
    total = sum(t.weight for t in terms)
    coverage = sum(t["weight"] for t in matches if t["proof"]) / max(total, 1)
    checks = [
        (7, bool(CONTACT.search(cv)), "Include an email address or phone number."),
        (7, len(sections) >= 2, "Use separate headings for skills, experience or education."),
        (6, bool(DATE.search(cv)), "Add dates to your roles or education."),
        (5, len(lines) >= 4 and not re.search(r"�|\x00|\t.*\t", cv), "Check the extracted text and separate entries into lines."),
        (7, "summary" in sections, "Add a short professional summary."),
        (8, bool({"work", "projects"} & sections), "Describe a role or a project under its own heading."),
        (5, "skills" in sections, "Group your skills under a clear heading."),
        (5, any(BULLET.match(s) and len(s.split()) >= 4 for s in lines), "Use bullets for concrete contributions."),
    ]
    scores = [round(25 * coverage), (0, 10, 18, 25)[min(len(impact), 3)]]
    scores.extend(sum(p for p, ok, _ in group if ok) for group in (checks[:4], checks[4:]))
    tips = [dict(points=p, message=msg) for p, ok, msg in checks if not ok]
    if scores[1] < 25:
        tips.append(dict(points=25-scores[1], message="Quantify up to three contributions with real figures, such as time saved or customers served."))
    return dict(score=sum(scores), scores=scores, terms=matches, impact=list(impact.values())[:3],
                tips=sorted(tips, key=lambda x: -x["points"]), coverage=round(coverage*100))
