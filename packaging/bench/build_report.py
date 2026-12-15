#!/usr/bin/env python3
"""Build the final Item 102 Markdown report (round 2) from evidence JSONs."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / "reports" / "item102" / "evidence"
R1 = ROOT / "reports" / "item102" / "round1" / "evidence"


def pct(a, b):
    if a is None or b in (None, 0):
        return "n/a"
    return f"{(b - a) / a * 100:+.1f}%"


def med(d, key):
    return (d.get(key) or {}).get("median", 0)


def zip_categories(path: Path) -> dict:
    out = {}
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            name = info.filename
            if "/app/frontend/" in name:
                key = "frontend"
            elif "/app/backend/" in name:
                key = "backend"
            else:
                key = "other"
            bucket = out.setdefault(key, {"files": 0, "bytes": 0, "zip_bytes": 0})
            bucket["files"] += 1
            bucket["bytes"] += info.file_size
            bucket["zip_bytes"] += info.compress_size
    return out


def build() -> str:
    r2 = json.loads((EV / "round2-benchmark.json").read_text(encoding="utf-8"))
    r1 = json.loads((R1 / "benchmark-summary.json").read_text(encoding="utf-8"))
    pp = json.loads((EV / "process-and-package-round2.json").read_text(encoding="utf-8"))
    upd = json.loads((EV / "update-verification.json").read_text(encoding="utf-8"))
    feat = json.loads((EV / "feature-validation.json").read_text(encoding="utf-8"))
    cross = json.loads((EV / "cross-version-update.json").read_text(encoding="utf-8"))
    shots = json.loads((EV / "screenshot-parity.json").read_text(encoding="utf-8"))
    lines: list[str] = []
    add = lines.append
    add("# Item 102 — Otimização de desempenho do JobTracker portátil (v0.3.0 → candidato final v0.3.1)")
    add("")
    add("Relatório final da rodada 2 (focada em pré-carregamento do fluxo Dashboard → Applications e no retorno ao verificador `cryptography` mantido/auditado com import tardio). Baseline imutável: `dist/JobTracker-Windows-x64-0.3.0.zip` (SHA-256 `f28155e4e72018df6e62921ccb82cf39e2326219aab95b855e678c9081cec43d`). Candidato final atualizado: `dist-candidate/JobTracker-Windows-x64-0.3.1.zip`. O candidato e as medições da rodada 1 foram preservados em `reports/item102/round1/` (ZIP antigo SHA-256 `e16e88b4981674ee1bcfd0129da3c47f39a3b4ee9d7c01fab7bbb61ed402e5cf`, relatório e evidências). Nada foi commitado, enviado ou publicado.")
    add("")
    add("## Resumo executivo (candidato final)")
    add("")
    pk0 = r2["package"]["baseline"]
    pk1 = r2["package"]["candidate"]
    add(f"- **ZIP**: {pk0['zip_bytes']:,} → {pk1['zip_bytes']:,} bytes ({pct(pk0['zip_bytes'], pk1['zip_bytes'])}), 129,2 → 56,9 MB.")
    add(f"- **Extraído**: {pk0['extracted_bytes']:,} → {pk1['extracted_bytes']:,} bytes ({pct(pk0['extracted_bytes'], pk1['extracted_bytes'])}), 301,9 → 99,6 MB; arquivos {pk0['extracted_files']:,} → {pk1['extracted_files']:,} ({pct(pk0['extracted_files'], pk1['extracted_files'])}).")
    add("- **Node.js/Next server eliminados do portátil**: UI é export estático da mesma build Next servida pelo FastAPI em origem/porta única (sem processo Node, sem segundo porto).")
    add("- **Partida**: pronta ~6,1–6,2 s → ~2,5 s (~-59%); tela usável ~6,7 s → ~3,0 s (vazio) e ~7,0 s → ~3,2 s (volumoso).")
    add("- **RAM/CPU/IO em repouso**: árvore do app ~339–354 MB → ~182–191 MB RSS (~-46%) e ~295–310 MB → ~134–142 MB privada (~-54%); CPU ociosa ~2,1–3,7% → 0,0%; leitura/escrita ociosas medidas ~0 bytes (app) e escrita do navegador de teste separada (~22–29 KB/3 s em ambos).")
    add("- **Dashboard → Applications (fixture grande, 7 amostras pareadas por variante)**: imediato 362 → 308 ms (**-54 ms / -14,9%**); com intenção (hover 120 ms) 343 → 280 ms (**-18,4%**); após leitura ociosa 337 → 282 ms (**-16,3%**). Total incluindo Dashboard: 1010 → 900 ms (-10,9%), 1004 → 808 ms (-19,5%) e 989 → 833 ms (-15,8%). CPU total sob uso caiu de 0,891 → 0,828 s (imediato) e escrita total de 2,44 → 2,16 MB (-11,5%).")
    add("- **Pré-carregamento**: dois chunks da rota Applications (`06kr…`, `31q3…`, ~178 KB) são buscados uma única vez ao ficar ocioso ou no hover/focus/touch do link, com `rel=prefetch` de baixa prioridade; navegação posterior usa cache (0 bytes de transferência, ~1 ms); zero requisições recorrentes na janela ociosa seguinte e zero links de prefetch em recarga na mesma aba; lista de Applications continua sendo buscada da API (registro criado após o prefetch aparece após navegar).")
    add("- **Verificação de atualização**: `cryptography` original (import tardio) restaurado; implementação própria de Ed25519 removida. Manifesto assinado válido aceito, assinatura adulterada/manifesto adulterado/ZIP adulterado/truncado rejeitados (17/17 checagens), atualização futura v0.3.1 aplicada com dados/.env preservados e v0.3.2 quebrado revertido pelo launcher candidato em perfil isolado.")
    add(f"- **Paridade visual**: {shots['identical']}/{shots['total_pairs']} pares de screenshots determinísticas idênticos (0 pixels diferentes).")
    add(f"- **Validação funcional do ZIP final**: {feat['checks']}/{feat['checks']} checagens (`feature-validation.json`), `verify_portable.py` passou, cross-version v0.3.0→final passou, backend 74 testes focados (inclui updater/exportação/importação/mocks de assistente) + 223 testes da rodada 1 reutilizados para código inalterado, frontend 42 testes/typecheck.")
    add("")
    add("**Limites:** não houve 100x geral. O launcher .NET (~49 MB RSS) e o navegador headless de teste (~289–322 MB RSS, separado) não foram alterados. Startup/repouso usam 3 repetições por perfil/modo; fluxo focado usa 7 amostras pareadas por variante; a tabela de API e as demais telas vêm da rodada 1 (backend de API inalterado) e estão marcadas como reaproveitadas. O `cryptography` é empacotado (+3,9 MB no ZIP / +10,3 MB extraído) e importado só na verificação de assinatura; em ambiente offline em que o check em segundo plano não completa a verificação, o custo residente medido foi ~+2 MB vs rodada 1; quando o check online verifica o manifesto, a extensão nativa é carregada sob demanda. O chunk de rota Applications é carregado após o evento `load` em callback ocioso (`requestIdleCallback`) ou na intenção; o custo de dashboard foi medido junto (não houve regressão).")
    add("")
    add("## Baseline, candidato final e caminhos")
    add("")
    add("- Baseline imutável: `dist/JobTracker-Windows-x64-0.3.0.zip` (SHA-256 `f28155e4e72018df6e62921ccb82cf39e2326219aab95b855e678c9081cec43d`).")
    add("- Candidato final: `dist-candidate/JobTracker-Windows-x64-0.3.1.zip`")
    add("- SHA-256 final: `783af578416d3afeb16ef387f93a9d41ca3846cffd442278d3d3a6982b5e3d60` (`dist-candidate/SHA256SUMS.txt`, `update-manifest.json` assinado e `update-manifest.sig`).")
    add("- Rodada 1 preservada: `reports/item102/round1/` (ZIP/SHA/manifesto antigos, `RELATORIO-round1.md`, evidências e screenshots).")
    add("- Evidências finais: `reports/item102/evidence/round2-benchmark.json`, `process-and-package-round2.json`, `update-verification.json`, `feature-validation.json`, `cross-version-update.json`, `screenshot-parity.json`, `screenshots/`, `backend-pytest-round2-targeted.txt`; evidências da rodada 1 em `round1/evidence/`.")
    add("- Scripts reproduzíveis: `packaging/bench/fixture.py`, `run_bench.py`, `bench_round2.py`, `compare_screenshots.py`, `validate_candidate.py`, `test_cross_version_update.py`, `test_update_candidate.py`, `build_report.py` (+ `harness.py`, `winmetrics.py`, `ui-flow.mjs`); `packaging/verify_portable.py`.")
    add("")
    add("## Metodologia")
    add("")
    add("- Fixtures sintéticas descartáveis (seed 102026, âncora 2026-12-14): `empty` (banco migrado/semeado sem registros) e `voluminous` (1.450 vagas, 3.356 histórico, 750 ações/1.080 itens de checklist, 350 compromissos, 500 contatos, 120 empresas, seções de perfil, 20 entrevistas). Nunca toca `data/` real nem navegador pessoal.")
    add("- Rodada 2 pareada e alternada na mesma máquina/fixture, caminhos com espaços; baseline e candidato extraídos limpos. Startup frio = cópia nova do perfil; quente = relançamento do perfil já inicializado. Métricas Win32 por árvore de processo (`JobTracker.exe` + `jat-backend.exe` + conhost) e navegador Playwright headless em árvore separada; 100 ms sampler para pico de memória, deltas de CPU/I/O por contadores de processo. `spawn_to_usable_ms` = spawn → Dashboard renderizado com dados; `ready_ms` = spawn → runtime/API/UI 200; ui_load = navegação headless. Acomodação de 2 s após abrir a tela antes do repouso de 3 s (para não atribuir o check de atualização em segundo plano ao repouso).")
    add("- Fluxo focado Dashboard → Applications: 7 amostras pareadas por variante e build, contexto de navegador novo por amostra (cache/sessionStorage limpos), ordem alternada; variantes `immediate` (clique logo após dashboard), `hover` (hover de 120 ms no link Applications antes do clique) e `idle_read` (800 ms de leitura no dashboard antes do clique). Tempos medidos por relógio do Node/Playwright; CPU e I/O do app e do navegador são deltas das árvores de processo durante dashboard+navegação.")
    add("- API e demais fluxos: **reaproveitados da rodada 1** (`round1/evidence/benchmark-summary.json`, 15 repetições/endpoint, 3 execuções de workload), pois o código dos endpoints e das telas não mudou nesta rodada; somente o fluxo Dashboard→Applications foi remedido pareado. Screenshots e validações foram refeitos sobre o ZIP final.")
    add("")
    add("## Pacote e disco (rodada 2)")
    add("")
    add("| Métrica | Baseline v0.3.0 | Candidato final v0.3.1 | Δ |")
    add("|---|---:|---:|---:|")
    add(f"| Tamanho ZIP (bytes) | {pk0['zip_bytes']:,} | {pk1['zip_bytes']:,} | {pct(pk0['zip_bytes'], pk1['zip_bytes'])} |")
    add(f"| Extraído (bytes) | {pk0['extracted_bytes']:,} | {pk1['extracted_bytes']:,} | {pct(pk0['extracted_bytes'], pk1['extracted_bytes'])} |")
    add(f"| Arquivos extraídos | {pk0['extracted_files']:,} | {pk1['extracted_files']:,} | {pct(pk0['extracted_files'], pk1['extracted_files'])} |")
    add(f"| Extração (1 amostra) | {pk0['extract_seconds']:.2f} s | {pk1['extract_seconds']:.2f} s | {pct(pk0['extract_seconds'], pk1['extract_seconds'])} |")
    add("")
    cat0 = zip_categories(ROOT / "dist" / "JobTracker-Windows-x64-0.3.0.zip")
    cat1 = zip_categories(ROOT / "dist-candidate" / "JobTracker-Windows-x64-0.3.1.zip")
    for key, label in (("frontend", "app/frontend"), ("backend", "app/backend"), ("other", "outros")):
        b = cat0[key]
        c = cat1[key]
        add(f"- ZIP `{label}`: {b['zip_bytes']/1e6:.2f} MB ({b['files']} arquivos, {b['bytes']/1e6:.1f} MB extraídos) → {c['zip_bytes']/1e6:.2f} MB ({c['files']} arquivos, {c['bytes']/1e6:.1f} MB extraídos), Δ ZIP {pct(b['zip_bytes'], c['zip_bytes'])} / Δ extraído {pct(b['bytes'], c['bytes'])}.")
    add("")
    add("Principais reduções: `app/frontend/node.exe` real de ~92 MB (34,5 MB no ZIP) + `node_modules`/standalone Next substituídos por export estático (~1,4 MB ZIP, ~4,5 MB extraído); backend com exclusão de `numpy`+`numpy.libs`, `psycopg2_binary`, `tiktoken`, `PIL/_avif`/fontes/WebP/CMS, `reportlab` podado (5,1 → 0,13 MB), metadados dist-info filtrados e CLI/MCP fora do bundle portátil. O `cryptography` original foi reincluído (rust.pyd de 10,3 MB extraído / 3,67 MB ZIP) para verificação Ed25519 mantida/auditada; `.exe` do backend é 31,2 MB extraído (30,7 MB no ZIP). Novos arquivos da rodada 2: `app/frontend/route-chunks.json` (mapa minúsculo rota→chunks embutido no `/runtime-config`, sem requisição extra).")
    add("")
    add("## Partida (mediana de 3 por perfil/modo; rodada 2 pareada)")
    add("")
    add("| Perfil / modo | ready_ms base → final | spawn_to_usable_ms base → final | ui_load_ms base → final | CPU até ready (s) base → final | I/O até ready leitura/escrita base → final (KB) |")
    add("|---|---:|---:|---:|---:|---:|")
    for profile in ("empty", "voluminous"):
        for kind, label in (("cold_summary", "frio"), ("warm_summary", "quente")):
            b = r2["startup"][profile][kind]["baseline"]
            c = r2["startup"][profile][kind]["candidate"]

            def pair(key, fmt=".0f"):
                x, y = med(b, key), med(c, key)
                return f"{x:{fmt}} → {y:{fmt}} ({pct(x, y)})"

            cpu = f"{med(b, 'ready_cpu_seconds'):.2f} → {med(c, 'ready_cpu_seconds'):.2f}"
            io = f"{med(b, 'ready_read_bytes')/1024:.0f}/{med(b, 'ready_write_bytes')/1024:.1f} → {med(c, 'ready_read_bytes')/1024:.0f}/{med(c, 'ready_write_bytes')/1024:.1f}"
            add(f"| {profile} / {label} | {pair('ready_ms')} | {pair('spawn_to_usable_ms')} | {pair('ui_load_ms')} | {cpu} | {io} |")
    add("")
    add("## RAM, CPU e I/O em repouso (mediana de 3; acomodação 2 s; repouso 3 s; rodada 2)")
    add("")
    add("| Perfil / modo / estado | App RSS pico base → final (MB) | App privado pico base → final (MB) | CPU app (% 1 núcleo) base → final | App leitura/escrita no repouso base → final (bytes) | Navegador RSS base → final (MB) / escrita base → final (bytes) |")
    add("|---|---:|---:|---:|---:|---:|")
    for profile in ("empty", "voluminous"):
        for kind, label in (("cold_summary", "frio"), ("warm_summary", "quente")):
            b = r2["startup"][profile][kind]["baseline"]
            c = r2["startup"][profile][kind]["candidate"]

            def rss(key):
                return f"{med(b,key)/1e6:.1f} → {med(c,key)/1e6:.1f}"

            add(f"| {profile}/{label} fechado | {rss('idle_closed_app_rss')} | {rss('idle_closed_app_private')} | {med(b,'idle_closed_app_cpu_pct'):.2f} → {med(c,'idle_closed_app_cpu_pct'):.2f} | {med(b,'idle_closed_app_read_bytes'):.0f}/{med(b,'idle_closed_app_write_bytes'):.0f} → {med(c,'idle_closed_app_read_bytes'):.0f}/{med(c,'idle_closed_app_write_bytes'):.0f} | — |")
            add(f"| {profile}/{label} aberto | {rss('idle_open_app_rss')} | {rss('idle_open_app_private')} | {med(b,'idle_open_app_cpu_pct'):.2f} → {med(c,'idle_open_app_cpu_pct'):.2f} | {med(b,'idle_open_app_read_bytes'):.0f}/{med(b,'idle_open_app_write_bytes'):.0f} → {med(c,'idle_open_app_read_bytes'):.0f}/{med(c,'idle_open_app_write_bytes'):.0f} | {med(b,'idle_open_browser_rss')/1e6:.1f} → {med(c,'idle_open_browser_rss')/1e6:.1f} / {med(b,'idle_open_browser_write_bytes'):.0f} → {med(c,'idle_open_browser_write_bytes'):.0f} |")
    add("")
    pbc = r2["process_breakdown"]["candidate"]
    pbb = r2["process_breakdown"]["baseline"]
    add("Decomposição por processo (medida à parte, perfil volumoso, check de atualização ativo):")
    add("")
    for label, pb in (("Baseline", pbb), ("Final", pbc)):
        procs = "; ".join(f"`{p['exe']}` {p['rss_bytes']/1e6:.1f} MB RSS/{p['private_bytes']/1e6:.1f} MB priv" for p in pb["processes"])
        add(f"- **{label}**: {procs}. Árvore: {pb['tree_idle_rss_bytes']/1e6:.1f} MB RSS / {pb['tree_idle_private_bytes']/1e6:.1f} MB privado; CPU em 4 s: {pb['idle_cpu_seconds_4s']:.4f} s; leitura {pb['idle_read_bytes_4s']} B / escrita {pb['idle_write_bytes_4s']} B.")
    add("")
    add("O ganho vem de eliminar `node.exe` (~91 MB) + servidor Next e reduzir o backend (~161 → ~119 MB). O launcher .NET (~49 MB) e o conhost (~8 MB) não mudaram.")
    add("")
    add("## Fluxo focado Dashboard → Applications (fixture grande; 7 amostras pareadas por variante; rodada 2)")
    add("")
    add("| Variante | Dashboard ms base → final | Applications ms base → final | Total ms base → final | CPU total sob uso (s) base → final | App CPU (s) base → final | Leitura total MB base → final | Escrita total MB base → final |")
    add("|---|---:|---:|---:|---:|---:|---:|---:|")
    labels_v = (("immediate", "imediato (clique após dashboard)"), ("hover", "intenção (hover 120 ms)"), ("idle_read", "ocioso (leitura 800 ms)"))
    for vkey, vlabel in labels_v:
        b = r2["flow"]["summary"]["baseline"][vkey]
        c = r2["flow"]["summary"]["candidate"][vkey]

        def pv(key):
            x, y = med(b, key), med(c, key)
            return f"{x:.0f} → {y:.0f} ({pct(x, y)})"

        add(f"| {vlabel} | {pv('dashboard_ms')} | {pv('nav_ms')} | {pv('total_ms')} | {med(b,'total_cpu_seconds'):.3f} → {med(c,'total_cpu_seconds'):.3f} ({pct(med(b,'total_cpu_seconds'),med(c,'total_cpu_seconds'))}) | {med(b,'app_cpu_seconds'):.3f} → {med(c,'app_cpu_seconds'):.3f} | {med(b,'total_read_bytes')/1e6:.1f} → {med(c,'total_read_bytes')/1e6:.1f} | {med(b,'total_write_bytes')/1e6:.2f} → {med(c,'total_write_bytes')/1e6:.2f} |")
    add("")
    pc = r2["flow"]["prefetch_check"]
    add(f"Verificação de comportamento do pré-carregamento: links `rel=prefetch` criados = `{pc['preload_links']}`; recursos de prefetch = " + ", ".join(f"`{x['name'].split('/')[-1]}` {x['duration_ms']} ms/{x['transfer_bytes']:,} B" for x in pc["prefetch_resource_entries"]) + f"; requisições deles = {pc['prefetch_request_count']} (prefetch + uso em cache com 0 bytes de transferência); requisições recorrentes na segunda janela ociosa = **{pc['recurring_requests_during_second_idle_window']}**; links de prefetch após recarregar a mesma aba = **{pc['same_tab_reload_preload_links']}**; flag de sessão = `{pc['session_flag']}`; registro criado após o prefetch e antes de navegar apareceu na lista = **{pc['fresh_record_visible_after_nav']}** (API `GET /api/applications/summary` chamada = {pc['fresh_list_api_called_on_nav']}).")
    add("")
    add("Interpretação: o atraso de +49 ms observado na rodada 1 era o custo dos chunks JS da rota Applications (`06kr…` e `31q3…`) carregados só no clique (mais disputa com prefetches de RSC). O pré-carregamento pontual elimina esse custo sem bloquear o boot: o chunk é buscado após `load` em `requestIdleCallback` (fallback `setTimeout` 600 ms) ou sob intenção no link (hover/focus/touch), uma única vez por rota/aba, com baixa prioridade e cache HTTP imutável; nenhuma API é cacheada ou antecipada por esse mecanismo, então não há dados obsoletos.")
    add("")
    add("## Evidências reaproveitadas da rodada 1 (backend de API inalterado nesta rodada)")
    add("")
    add("As medições abaixo vêm de `reports/item102/round1/evidence/benchmark-summary.json` (rodada 1, mesmo baseline imutável, 15 repetições/endpoint e 3 execuções de workload). O código dos endpoints não mudou na rodada 2; a alteração de backend foi apenas o retorno ao `cryptography` com import tardio no updater, fora do caminho das APIs, e a inclusão de `route-chunks.json` no `/runtime-config`.")
    add("")
    add("| Endpoint (volumoso) | first ms base → cand | p50 ms base → cand | p95 ms base → cand | Bytes médios base → cand |")
    add("|---|---:|---:|---:|---:|")
    bw = r1["labels"]["baseline"]["profiles"]["voluminous"]["workload"]
    cw = r1["labels"]["candidate"]["profiles"]["voluminous"]["workload"]
    for ep in bw["api"]:
        if "summary" in ep:
            continue
        b = bw["api"][ep]
        c = cw["api"][ep]
        add(f"| `{ep}` | {b['first_ms']['median']:.1f} → {c['first_ms']['median']:.1f} | {b['p50_ms']['median']:.1f} → {c['p50_ms']['median']:.1f} ({pct(b['p50_ms']['median'], c['p50_ms']['median'])}) | {b['p95_ms']['median']:.1f} → {c['p95_ms']['median']:.1f} | {b['avg_bytes']:,} → {c['avg_bytes']:,} |")
    add("")
    add("Destaques reaproveitados: `/api/insights/overview` p50 1.546 → 108 ms; ranking 1.245 → 159 ms; busca `q=Senior` 60 → 41 ms; `/api/applications/summary` novo (672 KB vs 1,5 MB do endpoint completo, -55%); remetentes mínimos de lembretes/labels; workspace compacto de entrevistas. Demais trocas de tela da rodada 1 (reaproveitadas): Insights 2.932 → 1.031 ms (-65%), Calendar 431 → 428 ms, Settings 388 → 382 ms, Profile 233 → 216 ms, Interviews 431 → 316 ms, Assistant 248 → 233 ms; Dashboard→Applications foi atualizado pela rodada 2 acima.")
    add("")
    add("## Paridade visual (ZIP final, recapturada)")
    add("")
    add(f"{shots['identical']}/{shots['total_pairs']} pares baseline × candidato final idênticos (0 pixels alterados, limiar 8), em `reports/item102/evidence/screenshot-parity.json`: empty (dashboard, applications, insights, settings, profile, assistant × light/dark = 12) e voluminous (+ studio, calendar, companies, platforms, knowledge, interviews × light/dark = 24). A captura aguarda imagens e oculta toasts de lembrete para determinismo; a alteração de pré-carregamento não muda DOM, layout, fontes, imagens ou temas. As screenshots da rodada 1 também foram preservadas em `round1/evidence/screenshots/`.")
    add("")
    add("## Verificação de atualizações e assinatura (perfil isolado)")
    add("")
    add(f"- `packaging/bench/test_update_candidate.py`: **{upd['checks'] - upd['failed']}/{upd['checks']}** checagens — manifesto assinado válido verificado pelo `cryptography` original; assinatura adulterada rejeitada; manifesto adulterado rejeitado; ZIP adulterado rejeitado por SHA-256; ZIP truncado rejeitado por tamanho; atualização futura v0.3.1 aplicada pelo launcher a um v0.2.9 simulado com dados e `.env` preservados; UI estática e `runtime-config` com `routeChunks` após atualizar; v0.3.2 quebrado revertido para v0.3.1 com dados/.env preservados e `last-error.json`; `cryptography/_rust.pyd` presente no bundle; `ed25519_verify.py` próprio ausente.")
    add(f"- `packaging/bench/test_cross_version_update.py`: {sum(1 for s in cross['steps'] if s['ok'])}/{len(cross['steps'])} passos — o ZIP imutável v0.3.0 e o updater/launcher antigos (código de `git show HEAD`) aceitaram o candidato final, preservando dados e `.env`; rollback de v0.3.2 quebrado pelo launcher candidato passou.")
    add("- `packaging/verify_portable.py --zip dist-candidate/JobTracker-Windows-x64-0.3.1.zip`: auditoria do ZIP final (658 arquivos), smoke com caminho com espaços, persistência, origem única, deep links, upgrade assinado simulado v0.2.9→v0.3.1, rejeição de pacote adulterado e rollback — passou.")
    add("")
    add("## Compatibilidade funcional após dependências removidas/podadas")
    add("")
    add(f"- `packaging/bench/validate_candidate.py` no ZIP final: **{feat['checks']}/{feat['checks']}** — inclui exportação PDF/DOCX (`studio/export`, `canvas/layout`), importação DOCX/PDF/PNG (`studio/import`), review/draft/matches/save de currículo, upload/download de documentos e currículos, backup ZIP/restore, CSV, assistente (threads, menções, anexos, notas, `/api/assistant/stream`), memória, entrevistas offline, insights, e integrações de IA via mocks de provedor: caminhos OpenAI/Anthropic importam o stack empacotado com chaves dummy e proxy fechado retornando erro de provedor (nunca `ImportError`/500).")
    add("- Backend focado: `tests/test_updater.py` (24, inclui assinatura inválida com `cryptography`), `test_resume_studio.py`, `test_assistant.py`, `test_career_stream.py`, `test_insights.py` → **74 passed** em 20 s (`reports/item102/evidence/backend-pytest-round2-targeted.txt`). Suíte completa de 223 testes da rodada 1 reutilizada para os demais módulos inalterados (`round1/evidence/backend-pytest.txt`).")
    add("- Frontend: 12 arquivos/42 testes passaram e `tsc --noEmit` passou após o pré-carregamento; lint sem erros (apenas warnings).")
    add("")
    add("## Mudanças da rodada 2 (arquivos)")
    add("")
    add("- **Pré-carregamento pontual**: `frontend/apps/web/lib/route-preload.ts` (novo; `rel=prefetch` baixa prioridade, dedupe em memória/sessionStorage, ignora chunks já no documento, nunca busca dados); `app/Sidebar.tsx` (gatilhos `onPointerEnter`/`onFocus`/`onTouchStart` nos links e agendamento único ocioso para `/applications` após `load` via `requestIdleCallback`); `services/api-base.ts` (tipo `routeChunks`); `backend/app/core/frontend.py` (`/runtime-config` inclui `routeChunks` lido de `route-chunks.json` com cache em memória; fallback sem arquivo); `packaging/build_portable.py` (gera `route-chunks.json` a partir dos `.txt`/`.html` exportados e exige no audit).")
    add("- **Ed25519**: `backend/app/services/updater.py` volta a usar `cryptography` (Ed25519PublicKey/InvalidSignature) com import dentro de `verify_manifest_signature` (tardio); `backend/app/services/ed25519_verify.py` removido; `packaging/build_portable.py` reinclui `cryptography` (sem exclusão/skip de metadata).")
    add("- **Benchmark/validação**: `packaging/bench/bench_round2.py` (novo, foco pareado + startup/repouso/flow/CPU/IO), `test_update_candidate.py` (novo), `ui-flow.mjs` (comandos de pageinfo/requests/hover/expectText e espera de imagens para screenshots), `build_report.py` atualizado; `route-chunks.json` incluído no pacote.")
    add("")
    add("## Lacunas e riscos residuais")
    add("")
    add("- Sem 100x geral; maiores ganhos são remoção de runtime/duplicatas e poda do bundle; launcher .NET e navegador dominam o consumo restante.")
    add("- Tabela de API e telas não relacionadas são da rodada 1 (reaproveitadas); somente o fluxo Dashboard→Applications, startup/repouso/IO/CPU e validações foram remedidos na rodada 2.")
    add("- `cryptography` é carregado sob demanda na verificação de assinatura; em máquina offline o check em segundo plano pode falhar antes de carregá-lo, então o RSS online após um check bem-sucedido pode ser alguns MB maior que o medido. O ZIP/extraído finais já incluem o custo em disco.")
    add("- O pré-carregamento depende de `route-chunks.json` gerado no build portátil; em `npm run dev`/fonte o `/runtime-config` não tem `routeChunks` e o helper é no-op (sem mudança funcional). Em navegadores sem `requestIdleCallback` usa `setTimeout(600 ms)`. Testado em Chromium headless; Firefox/Safari não foram medidos.")
    add("- O baseline `dist/JobTracker-Windows-x64-0.3.0.zip` não foi alterado; o candidato final está em `dist-candidate/` e a rodada 1 preservada em `reports/item102/round1/`.")
    add("")
    add("## Reprodução")
    add("")
    add("```powershell")
    add("backend\\.venv\\Scripts\\python.exe packaging\\bench\\fixture.py --profile empty --out C:\\Users\\Conta\\AppData\\Local\\Temp\\opencode\\jat-bench\\fixtures\\empty")
    add("backend\\.venv\\Scripts\\python.exe packaging\\bench\\fixture.py --profile voluminous --out C:\\Users\\Conta\\AppData\\Local\\Temp\\opencode\\jat-bench\\fixtures\\voluminous")
    add("backend\\.venv\\Scripts\\python.exe packaging\\bench\\bench_round2.py --baseline-zip dist\\JobTracker-Windows-x64-0.3.0.zip --candidate-zip dist-candidate\\JobTracker-Windows-x64-0.3.1.zip --profiles empty,voluminous --cold-reps 3 --warm-reps 3 --flow-samples 7 --idle-seconds 3 --settle-seconds 2 --out reports\\item102\\evidence\\round2-benchmark.json")
    add("backend\\.venv\\Scripts\\python.exe packaging\\bench\\compare_screenshots.py --dir reports\\item102\\evidence\\screenshots --out reports\\item102\\evidence\\screenshot-parity.json")
    add("backend\\.venv\\Scripts\\python.exe packaging\\bench\\test_update_candidate.py --candidate-zip dist-candidate\\JobTracker-Windows-x64-0.3.1.zip --out reports\\item102\\evidence\\update-verification.json")
    add("backend\\.venv\\Scripts\\python.exe packaging\\bench\\validate_candidate.py --zip dist-candidate\\JobTracker-Windows-x64-0.3.1.zip --out reports\\item102\\evidence\\feature-validation.json")
    add("backend\\.venv\\Scripts\\python.exe packaging\\bench\\test_cross_version_update.py --candidate-zip dist-candidate\\JobTracker-Windows-x64-0.3.1.zip --out reports\\item102\\evidence\\cross-version-update.json")
    add("backend\\.venv\\Scripts\\python.exe packaging\\verify_portable.py --zip dist-candidate\\JobTracker-Windows-x64-0.3.1.zip")
    add("```")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    report = ROOT / "reports" / "item102" / "RELATORIO.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(build(), encoding="utf-8")
    print(f"wrote {report} ({len(report.read_text(encoding='utf-8').splitlines())} lines)")
