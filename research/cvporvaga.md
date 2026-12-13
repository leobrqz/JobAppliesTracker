# CVporVaga e Resume studio

Levantamento em 12 de dezembro de 2026. O foco é o caminho de quem se candidata, da leitura da vaga à versão enviada. Consultei as páginas públicas, a política de dados e os termos. Não usei currículos pessoais, área paga ou APIs privadas da plataforma. As afirmações do fornecedor descrevem o produto. Não houve auditoria de seu processamento interno nem comparação estatística de resultados em processos seletivos.

## O que dá para verificar

| Etapa | Evidência pública | Decisão no JobTracker |
| --- | --- | --- |
| Entrada | O [diagnóstico](https://cvporvaga.com.br/ats-quiz) coleta contexto da busca, aceita PDF ou imagem de até 5 MB e recebe a descrição ou uma vaga do portal. A [página inicial](https://cvporvaga.com.br/) também anuncia entrada por URL. | Reaproveitar a aplicação salva e a importação por URL. Oferecer texto, perfil, PDF, imagem e DOCX de até 10 MB. Mostrar a extração antes da nota. |
| Perfil | O [criador](https://cvporvaga.com.br/criar-curriculo?iniciar=1&lp=home) anuncia perguntas, dados do LinkedIn ou CV anterior e reutilização do perfil. | Um perfil estruturado alimenta quantas versões forem necessárias. Um PDF exportado do LinkedIn entra como arquivo comum. Não há integração direta com a conta do LinkedIn. |
| Nota | A [metodologia](https://cvporvaga.com.br/sobre) atribui até 25 pontos a cada um de quatro eixos e diz que os termos são contados por código. | Cálculo determinístico. Abrir o termo mostra a frase da vaga e um trecho correspondente. Pesos e lista de requisitos editáveis. |
| Reescrita | O [fluxo anunciado](https://cvporvaga.com.br/) oferece modelos, adaptação de idioma, PDF e revisão por IA. A [explicação do produto](https://cvporvaga.com.br/sobre) descreve perguntas sobre lacunas e comparação das notas. | A versão original é preservada. A pessoa fornece exemplos que faltavam. Cada edição gera nova avaliação com a mesma régua. PDF e DOCX, prévia de PDF e carta editável. |
| Recomendação | O [portal](https://cvporvaga.com.br/vagas) filtra anúncios. A [página sobre](https://cvporvaga.com.br/sobre) cita Gupy, Greenhouse e parceiros. Os [planos](https://cvporvaga.com.br/precos) incluem cartas. | Comparar o currículo com até 100 vagas salvas recentes com descrição. Não há índice próprio de vagas externas, disparo de alertas de vagas novas ou candidatura automática. |
| Recrutamento | A [oferta empresarial](https://cvporvaga.com.br/empresas) descreve classificação de múltiplos candidatos, evidências e perguntas. | O sentido da comparação é inverso. Uma pessoa avalia suas opções, sem receber dados de terceiros. |
| Dados | A [política](https://cvporvaga.com.br/privacy) descreve recomendações, provedores de IA e dados agregados. Os [termos](https://cvporvaga.com.br/terms) apontam limites do conteúdo gerado. | O processamento padrão ocorre na instalação do JobTracker. Documentos só entram na biblioteca ou nos anexos por ação explícita. A busca de URL acessa o site da vaga. |

### Tecnologia observável e limites

O HTML público da [home](https://cvporvaga.com.br/) referencia recursos em `/_next/static/chunks/`, marcação associada ao Next.js e a fonte Plus Jakarta Sans. Isso é evidência sobre a camada web. Não identifica runtime do serviço de documentos, mecanismo de OCR, renderer, provedor de IA, modelo, embeddings, banco, filas, prompts ou pesos internos de cada critério. Não encontrei publicação técnica do operador confirmando essas peças. Não é possível concluir que o site use as bibliotecas escolhidas aqui.

Uma decomposição funcional compatível com as telas seria extrair o CV e a vaga, identificar requisitos, buscar evidências, calcular a nota, pedir fatos faltantes, reescrever e renderizar. A ordem dos serviços internos e o uso de modelos em cada etapa não são públicos. A [documentação da Greenhouse](https://support.greenhouse.io/hc/en-us/articles/200989175-Unsuccessful-resume-parse) descreve problemas reais de extração em imagens e layouts complexos. Ela não valida qualquer fórmula universal de nota ou limiar de aprovação.

## Implementação do JobTracker

Abra **Resume studio**, use **Tailor resume** nos detalhes de uma candidatura ou **Analyze** ao lado de um arquivo do perfil. A interface acompanha o idioma inglês do projeto. Ao abrir um termo ausente, escreva uma contribuição verificável antes de incluí-la. Compare as abas e revise a prévia antes de exportar. **Save to profile** grava um arquivo na biblioteca. **Attach to job** cria um anexo da aplicação sem alterar o currículo principal. Rascunhos ficam em memória até sair da tela.

1. [Entrada de arquivos](../backend/app/services/resume_files.py) usa PDFium por pypdfium2, python-docx e Pillow. Uma imagem ou página com menos de 15 caracteres de texto extraído exige confirmação para transcrição via API. Apenas essas páginas são enviadas como JPEG. Há limite de 20 páginas de PDF, cinco páginas digitalizadas e 40 mil caracteres de texto. Revise a ordem das colunas, acentuação, números e texto de tabelas.
2. [API](../backend/app/routes/resume_studio.py) expõe importação, perfil, análise, rascunho, reescrita opcional, classificação e exportação. O fluxo reutiliza FastAPI, o controle de origem do projeto, o perfil no SQLite e os serviços anteriores de anexos, biblioteca e captura. O [cliente](../frontend/apps/web/app/studio/Editor.tsx) cancela avaliações vencidas enquanto o texto muda.
3. [Extração e nota](../backend/app/services/resume_analysis.py) usam vocabulário bilíngue, limites de palavra, equivalências explícitas, contexto de seções e termos desconhecidos recorrentes ou com grafia distintiva. Os 30 primeiros candidatos podem ser refinados até 40. A lista pode omitir especialidades ou confundir termos ambíguos. A evidência é lexical. Não valida senioridade, fluência, autoria, tempo de experiência, formação obrigatória ou contexto completo.
4. [Geração](../backend/app/services/resume_draft.py) usa uma lista permitida de campos do perfil. Salários, notas privadas e campos livres personalizados ficam fora. O modo padrão encurta construções conhecidas, prioriza itens dentro de cada bloco, organiza competências e produz resumo e carta a partir do material disponível. Não traduz todo o histórico. Sem evidências suficientes, o texto pode mudar pouco. Confira nomes, escopo, números e qualificações.
5. A exportação gera uma coluna A4 com texto selecionável, via ReportLab e python-docx. A nota avalia o texto no editor, não a interpretação do arquivo final por uma empresa. O teste de ida e volta compara texto, acentos e ordem dos dois modelos.

### Fórmula reproduzível

| Critério | Cálculo |
| --- | --- |
| Termos | Peso 3 para obrigatório, 2 para geral, 1 para desejável. Arredondar 25 × soma dos pesos encontrados / soma de todos os pesos. Cada conceito conta uma vez. |
| Impacto | Zero, uma, duas ou três contribuições distintas com quantidade e unidade reconhecíveis valem respectivamente 0, 10, 18 e 25. A heurística não mede a importância do resultado. |
| Leitura | Contato 7, pelo menos duas categorias de seções com conteúdo 7, ano 6, quatro linhas sem problemas específicos de extração 5. |
| Estrutura | Resumo 7, trabalho ou projetos 8, competências 5, ao menos um tópico descritivo 5. |

Exemplo reproduzido em [teste](../backend/tests/test_resume_studio.py). SQL e PostgreSQL obrigatórios, Python e Power BI desejáveis. Um CV com SQL, Postgres e Power BI cobre 7 de 8 pontos de peso. A cobertura exibida é 88%, o eixo de palavras vale 22 de 25 e a soma do exemplo é 75. A classificação de vagas usa cobertura, evitando que a estrutura do mesmo currículo influencie a ordenação.

### O que a nota diz sobre a Gupy

A pontuação do JobTracker usa os quatro eixos descritos pelo [CvPorVaga](https://cvporvaga.com.br/sobre) e uma fórmula própria. O rótulo **Resume score** indica o que foi medido. Uma nota de 85 não indica 85% de chance de avançar, posição no ranking ou nota oficial de uma plataforma de recrutamento.

A [documentação da Gupy para recrutadores](https://suporte.gupy.io/s/suporte/article/Como-utilizar-a-nova-ordenacao-de-candidaturas-da-Gupy?language=pt_BR) descreve tecnologia própria. Na configuração padrão entram experiência, formação, cursos e certificados, distância, indicação e candidatura interna. Na personalização, a empresa pode escolher entre nove critérios, incluindo habilidades, idiomas e fit cultural, distribuindo 100% de peso entre os selecionados. Os critérios disponíveis dependem da configuração da vaga. O anúncio e o PDF por si só não permitem reconstruir esses pesos ou a comparação com outros candidatos.

O [preenchimento automático da Gupy](https://suporte.gupy.io/s/suporte/article/Como-a-Gupy-trata-os-dados-do-curriculo-no-preenchimento-automatico-parser?language=pt_BR) extrai dados para campos estruturados. Confira se cargos, datas, formação e realizações foram importados corretamente. O JobTracker prioriza a exibição de trechos em experiência e projetos quando encontra exemplos de uso de uma competência. Essa distinção orienta a escrita e não muda os pesos da nota.

### IA opcional

Escolha **Model** e **Effort** ao revisar um currículo ou importar uma digitalização. O navegador lembra a última escolha enviada por provedor e separa as preferências das duas tarefas. O catálogo do Codex vem de [model/list](https://developers.openai.com/codex/app-server/) na conta do backend. Os modelos de API vêm de uma lista do projeto e das variáveis de ambiente. Para modelos personalizados sem níveis conhecidos, vale o esforço padrão do provedor. As opções das APIs seguem a [documentação da OpenAI](https://developers.openai.com/api/docs/models/gpt-5.4-mini) e a [documentação da Anthropic](https://platform.claude.com/docs/en/build-with-claude/effort). A disponibilidade depende da conta.

**Codex com ChatGPT** funciona sem chave de API. Instale o [Codex CLI](https://developers.openai.com/codex/cli/) no computador do backend, execute `codex login` e escolha ChatGPT. Confira o acesso com `codex login status`. Em **Draft → Review & rewrite**, escolha **Send to Codex**. A opção aparece quando o executável é detectado. A autenticação é conferida antes de enviar o conteúdo. Os limites de uso da conta se aplicam.

A [integração](../backend/app/services/resume_codex.py) inicia o [Codex App Server](https://developers.openai.com/codex/app-server/) em segundo plano, usando stdio e uma sessão temporária por solicitação. O modelo é remoto e segue a configuração do CLI. O processo recebe os dados do documento pelo protocolo, sem argumentos de terminal com texto do usuário. A sessão usa modo de leitura, sem shell, busca ou ferramentas externas. O processo encerra ao terminar ou após 180 segundos. Em `backend/.env`, os ajustes opcionais são `CODEX_MODEL`, `CODEX_EXECUTABLE` (caminho absoluto até o binário nativo) e `CODEX_ENABLED=false` para desativação. Reinicie o backend após alterar as variáveis.

**APIs diretas** ficam disponíveis com uma chave da [OpenAI](https://platform.openai.com/api-keys) ou da [Anthropic](https://platform.claude.com/settings/keys). Preencha uma ou ambas em `backend/.env`, conforme [o exemplo](../backend/.env.example), e reinicie o backend. O modelo de cada provedor pode ser trocado em `OPENAI_MODEL` ou `ANTHROPIC_MODEL`. Escolha modelos com suporte a imagens e saídas estruturadas. Guarde as chaves somente no backend e mantenha o servidor restrito ao computador de uso.

Em **Draft → Review & rewrite**, escolha um provedor para enviar o rascunho, cargo, empresa, descrição e requisitos prioritários. A transcrição de imagens é uma ação separada. Cada confirmação pode gerar cobrança. O [cliente de API](../backend/app/services/resume_ai.py) usa a [Responses API da OpenAI](https://developers.openai.com/api/docs/guides/structured-outputs) com `store: false` ou a [Messages API da Anthropic](https://platform.claude.com/docs/en/build-with-claude/structured-outputs). Não há troca de provedor ou repetição automática em caso de erro. A nota, as edições manuais e a geração dos arquivos dispensam chamadas de IA.

O [prompt editorial](../backend/app/services/resume_editor.py) pede uma reescrita substancial, uma crítica ligada à vaga, uma pergunta específica e uma hipótese de impacto para verificação. A resposta estruturada mantém os comentários separados do documento. **Apply rewrite** aplica somente o conteúdo do currículo editável. O servidor rejeita acréscimos detectáveis de números e termos. Essa verificação não garante que as relações de causa, autoria ou escopo estejam corretas. Revise a proposta antes de aceitar.

### Validação

Os testes de [backend](../backend/tests/test_resume_studio.py) cobrem pesos, limites lexicais, negação simples, arquivos inválidos, OCR, exportação, dados privados e rejeição de respostas simuladas. Os [testes de navegador](../frontend/e2e/studio.spec.ts) percorrem o diagnóstico, recálculo, edição, prévia, downloads, biblioteca e anexo. A qualidade de tradução e reescrita de um modelo específico exige avaliação com esse modelo. Para comparar eficácia com outro produto seria necessário um conjunto comum de vagas e currículos autorizados, requisitos anotados por humanos, medição de omissões e falsos positivos e revisão cega das versões finais.
