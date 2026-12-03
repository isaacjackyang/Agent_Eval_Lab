# 本機 Agent 評測實驗室<br>Agent Eval Lab

在本機執行、評分和比較 Agent。專案包含 Layer C 任務、Layer B 回歸測試、基準設定追蹤、Nightly 演化、Relayer 掃描，以及可操作的儀表板。<br>
Run, score, and compare agents locally. The lab includes Layer C tasks, Layer B regression tests, baseline tracking, nightly evolution, Relayer scans, and an interactive dashboard.

Relayer 熱圖的設計受到 David Noel Ng 的 RYS 文章啟發。<br>
The Relayer heat-map design draws on David Noel Ng’s [RYS article](https://dnhkng.github.io/posts/rys/).

## 快速開始<br>Quick Start

從儲存庫根目錄執行以下命令。測試使用 Python 3.12 驗證。<br>
Run these commands from the repository root. The test suite was verified with Python 3.12.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests
```

用內建 OpenClaw stub 執行一個固定種子的數學任務。這個範例可離線驗證任務生成、runner、評分及產物輸出。<br>
Run a fixed-seed math task with the bundled OpenClaw stub. This offline example exercises task generation, the runner, scoring, and artifact writing.

```sh
python scripts/run_single.py --config configs/experiments/local_stub_openclaw.json --task-type math --seed 21
```

成功時，CLI 回傳的 `status` 為 `passed`。若候選通過基準採用門檻，單次執行也可能更新實驗設定指定的 `paths.baseline_path`。<br>
On success, the CLI returns `status: passed`. A single run can also update the experiment’s `paths.baseline_path` if the candidate clears the promotion gate.

啟動儀表板後，開啟本機網址。儀表板會顯示最近的分數、即時進度和事件。<br>
Start the dashboard and open the local URL to see recent scores, live progress, and events. [Dashboard](http://127.0.0.1:8765/dashboard.html)

```sh
python scripts/serve_dashboard.py --port 8765
```

Windows 可使用以下命令在背景啟動及停止服務。啟動命令也會開啟瀏覽器。<br>
On Windows, use these commands to start and stop the background service. The start command also opens the browser.

```bat
start_serve_dashboard.cmd
stop_serve_dashboard.cmd
```

產生熱圖 PNG 需要 Pillow 和支援繁體中文的字型。Windows 可使用微軟正黑體。Debian／Ubuntu 可安裝 `fonts-noto-cjk`。也可透過 `AGENT_EVAL_CJK_FONT` 指定字型檔路徑。<br>
PNG heat maps require Pillow and a Traditional Chinese font. Use Microsoft JhengHei on Windows or install `fonts-noto-cjk` on Debian or Ubuntu. You can also point `AGENT_EVAL_CJK_FONT` at a font file.

## 目前支援的功能<br>Current Capabilities

- **單次評測與批次測試**<br>
  **Single runs and suites**<br>
  單次執行會建立工作區、生成任務、呼叫 runner、評分、寫入結果並還原工作區。Suite 可依種子重複執行。`deployment`、`handoff`、`operations` 為文件檢索，`math` 為數學推理。`logic` 為邏輯判斷與推理，可明確選用。`auto` 依種子在三種文件檢索任務及數學中選擇。<br>
  Each run creates a workspace, generates a task, calls the runner, scores the result, writes artifacts, and restores the workspace. Suites repeat runs across seeds. `deployment`, `handoff`, and `operations` are document retrieval tasks, and `math` covers mathematical reasoning. Select `logic` explicitly for logical judgment and reasoning. `auto` uses the seed to choose among the three retrieval tasks and math.
- **評分與基準**<br>
  **Scoring and baselines**<br>
  驗證器對部分正確結果給分，並以完全符合預期答案作為通過條件。基準採用另依適應度、回歸通過率、穩定性與誠實性門檻判定。<br>
  Verifiers award partial credit and require an exact match to pass. Baseline promotion uses configured thresholds for fitness, regression pass rate, stability, and honesty.
- **儀表板與診斷**<br>
  **Dashboard and diagnostics**<br>
  可啟動或停止單次、批次、Nightly 和 Relayer 掃描，也可調整熱圖參數、查看基準與回退、候選演化、失敗叢集及 trace 回放摘要。<br>
  Start or stop single runs, suites, nightly jobs, and Relayer scans. Adjust heat-map controls and inspect baseline and rollback history, candidate lineage, failure clusters, and trace replay summaries.
- **雙語輸出**<br>
  **Bilingual output**<br>
  新產生的 Markdown 熱圖、Relayer 掃描及驗證報告，以及 PNG 熱圖與儀表板分數圖，都採繁體中文在上、英文在下的格式。<br>
  Newly generated Markdown reports for heat maps, Relayer scans, and verification, along with PNG heat maps and the dashboard score chart, display Traditional Chinese above English.

## Runner 與實驗設定<br>Runners and Experiment Configurations

| Runner | 用途<br>Use | 設定<br>Configuration |
| --- | --- | --- |
| `llama_cpp_agent` | 連線至本機 llama.cpp 相容 API。設定 `llama_cpp.base_url` 與 `llama_cpp.model`，使其符合已啟動的服務。<br>Connects to a local llama.cpp-compatible API. Set `llama_cpp.base_url` and `llama_cpp.model` to match the running server. | [`local_llama_cpp_agent.json`](configs/experiments/local_llama_cpp_agent.json) |
| `openclaw_cli` | 真實執行需配置 OpenClaw CLI、模型及所選 sandbox。內建 stub 可在無模型環境測試同一套 runtime 流程。<br>Live runs require OpenClaw CLI, a model, and the selected sandbox. The bundled stub exercises the same runtime workflow without a model. | [`default_mvp.json`](configs/experiments/default_mvp.json) · [`local_stub_openclaw.json`](configs/experiments/local_stub_openclaw.json) |
| `session_mock` | 提供本機規則式執行與模擬層堆疊，用於測試流程及層執行順序。<br>Provides rule-based execution and a mock layer stack for pipeline and layer-order tests. | 在實驗設定中設定 `"runner": "session_mock"`。<br>Set `"runner": "session_mock"` in an experiment configuration. |

OpenClaw runtime 預設會準備暫存設定、執行 smoke test、記錄每個 CLI 命令，並在執行後清理暫存 Agent。<br>
By default, the OpenClaw runtime prepares temporary configuration, performs a smoke test, journals each CLI command, and cleans up the temporary agent after the run.

在本次工作區檢查中，OpenClaw stub 的 `math` 任務（種子 21）通過，`deployment` 任務（種子 21）因輸出格式未通過驗證。<br>
In this workspace check, the OpenClaw stub passed the `math` task with seed 21. The `deployment` task with seed 21 failed output-format validation.

連上本機模型服務後，可用以下命令測試文件檢索。<br>
Once the local model server is running, use these commands to benchmark retrieval.

```sh
python scripts/run_single.py --config configs/experiments/local_llama_cpp_agent.json --task-type deployment --seed 21
python scripts/run_suite.py --config configs/experiments/local_llama_cpp_agent.json --task-type handoff --runs 5 --seed-start 31
```

## Nightly 演化與熱圖<br>Nightly Evolution and Heat Maps

| 模式<br>Mode | 行為<br>Behavior |
| --- | --- |
| `model_params` | 每輪只修改一項模型取樣參數。<br>Changes one model sampling parameter per round. |
| `architecture_program` | 每輪試驗一個 Agent 檢索策略預設組合。<br>Tests a retrieval-policy preset per round. |
| `heat_map` | 固定基準，掃描起始層 `i` 與結束層 `j` 組成的區間。輸出 `probe_a`、`probe_b` 與 `combined` 相對基準的分數差，並可驗證排名前幾的候選。<br>Holds the baseline fixed and scans windows defined by start layer `i` and end layer `j`. Produces `probe_a`, `probe_b`, and `combined` score deltas and can verify the top-ranked candidates. |

逐輪搜尋先檢查回歸門檻，再以 Layer C 分數決定是否更新當輪參考。Layer C 分數相同時比較適應度。最終寫入基準前會再套用設定的基準門檻。<br>
The sequential search checks the regression floor before using Layer C score to update its reference configuration. Fitness breaks ties. The configured baseline gate runs before the final baseline is written.

Nightly 熱圖會先依掃描結果選出候選並套用基準門檻，再執行前幾名的驗證並記錄結果。<br>
Nightly heat-map mode selects a candidate from the scan and applies the baseline gate, then runs and records top-candidate verification.

以下熱圖範例把層範圍限制在 0 至 3 層。可從儀表板或 CLI 調整探針、種子、區塊長度、重複次數與驗證規模。<br>
The heat-map example limits the scan to layers 0 through 3. The dashboard and CLI expose settings for probes, seeds, block length, repeats, and verification size.

探針 A 和 B 都可選擇「邏輯判斷與推理」。題目要求依據條件規則判斷主張為可推得、相矛盾或資訊不足。CLI 可加上 `--heat-map-probe-a-task-type logic`；Relayer 探針掃描可設定 `nightly.heat_map.probe_a.task_type` 為 `logic`。<br>
Either probe can use Logical Judgment and Reasoning. Each task asks whether a claim is entailed, contradicted, or unknown given conditional rules. Add `--heat-map-probe-a-task-type logic` on the nightly CLI or set `nightly.heat_map.probe_a.task_type` to `logic` for a Relayer probe scan.

```sh
python scripts/run_nightly.py --config configs/experiments/local_llama_cpp_agent.json --evolution-mode model_params --seed-start 500
python scripts/run_nightly.py --config configs/experiments/local_llama_cpp_agent.json --evolution-mode heat_map --heat-map-start-layer-min 0 --heat-map-end-layer-max 3 --heat-map-max-block-len 2 --seed-start 500
```

將 `SUITE_ID` 換成既有 Nightly 熱圖的測試組 ID。`build_heatmap.py` 可從既有 JSON 重建雙語 Markdown 和 PNG。`verify.py` 會重新執行候選驗證。兩個指令也接受 `--artifact`。<br>
Replace `SUITE_ID` with an existing nightly heat-map suite ID. `build_heatmap.py` regenerates bilingual Markdown and PNGs from the saved JSON. `verify.py` reruns candidate verification. Both commands also accept `--artifact`.

```sh
python scripts/build_heatmap.py --suite-id SUITE_ID
python scripts/verify.py --suite-id SUITE_ID --candidate-runs 8
```

## Relayer 掃描<br>Relayer Scans

先預覽候選區間和層執行順序，再進行有限候選掃描。移除 `--max-candidates` 即可掃描設定內所有有效區間。<br>
Preview candidate windows and their layer execution order before running a bounded scan. Omit `--max-candidates` to scan all valid windows in the configuration.

```sh
python scripts/preview_relayer_scan.py --config configs/experiments/local_llama_cpp_agent.json --limit 10
python scripts/run_relayer_scan.py --config configs/experiments/local_llama_cpp_agent.json --max-candidates 8
```

- `heat_map_probes` 是隨附實驗設定的預設掃描評分模式。它透過設定的 runner 執行兩組探針。`mock` 使用模擬分數。若要純離線測試掃描及匯出，可在實驗設定副本將 `relayer.scan.scoring_mode` 設為 `mock`，並將 `relayer.scan.verify.enabled` 設為 `false`。<br>
  The bundled experiment configurations select `heat_map_probes`, which runs both probe sets through the configured runner. `mock` uses synthetic scores. For a fully offline scan and export check, copy an experiment configuration, set `relayer.scan.scoring_mode` to `mock`, and set `relayer.scan.verify.enabled` to `false`.
- 掃描會儲存逐格結果。續跑時指定相同設定及原本的 `--output-dir`，並加上 `--resume` 或 `--skip-completed` 以重用已儲存的格點。`--max-workers` 適用於模擬掃描。探針評分目前逐一執行。<br>
  Scans save results per cell. To reuse completed cells, pass `--resume` or `--skip-completed` with the same configuration and original `--output-dir`. `--max-workers` applies to synthetic scans. Probe scoring currently runs one candidate at a time.
- 啟用前幾名驗證時，候選會再經 Layer C 評測及 Layer B 回歸測試，由基準門檻決定是否採用。<br>
  With top-candidate verification enabled, candidates undergo Layer C evaluation and Layer B regression tests before the baseline gate decides whether to promote one.
- `metadata_only` 記錄層計畫。`mock_layer_stack` 可用於模擬執行順序。`runtime_patch` 依 `relayer.runtime_backend.command` 呼叫外部後端。隨附的 stub 驗證呼叫協定和請求層覆寫。要實際複製模型前向運算的層，仍需提供支援此操作的專用後端。<br>
  `metadata_only` records the layer plan. `mock_layer_stack` simulates execution order. `runtime_patch` invokes the external backend configured by `relayer.runtime_backend.command`. The bundled stub exercises the protocol and request-level overrides. Duplicating layers in the model’s forward pass requires a compatible backend. [Runtime stub](scripts/fixtures/relayer_runtime_stub.py)

## 主要輸出<br>Key Outputs

| 路徑<br>Path | 內容<br>Contents |
| --- | --- |
| `runs/artifacts/<run_id>.json` · `runs/traces/<run_id>.jsonl` | 執行結果與逐事件 trace。<br>Run results and event-by-event traces. |
| `runs/live_status.json` · `runs/live_stream.jsonl` · `runs/control/` | 儀表板即時狀態、事件與背景服務日誌。<br>Dashboard status, live events, and background service logs. |
| `reports/*_history.json` · `reports/rollback_events.json` · `reports/failure_clusters.json` | 評分、設定、基準及驗證歷程，以及回退與失敗診斷資料。<br>Score, configuration, baseline, and verification history, plus rollback and failure diagnostics. |
| `reports/heat_maps/<suite_id>/` | `README.md`、`heatmap.png`、矩陣 CSV、格點資料及分項目錄。驗證執行時會另存 `verification.md` 與 `verification.json`。<br>`README.md`, `heatmap.png`, matrix CSV, cell data, and channel directories. Verification adds `verification.md` and `verification.json`. |
| `reports/relayer_scans/<run_id>/` | 掃描報告、結果摘要、彙總 CSV、逐格資料、續跑狀態，以及 `artifacts/heatmap.png`。驗證執行時會另存 `verification.md` 與 `verification.json`。<br>Scan report, result summary, aggregate CSV, per-cell data, resume state, and `artifacts/heatmap.png`. Verification adds `verification.md` and `verification.json`. |
| `runs/openclaw_runtime/<run_id>/` | runtime 報告、生命週期、smoke test、命令記錄與個別 stdout／stderr。<br>Runtime report, lifecycle log, smoke-test report, command journal, and per-command stdout and stderr. |
| `runs/relayer_runtime/<run_id>/` | 外部 Relayer backend 的 manifest、回傳結果、stdout 與 stderr。<br>Manifest, result, stdout, and stderr from the external Relayer backend. |

## 相關文件<br>Project References

- 架構與資料流圖。<br>
  Architecture and data-flow diagrams. [Data flow](docs/diagrams/openclaw_eval_lab_data_flow.drawio) · [Runtime logic](docs/diagrams/openclaw_eval_lab_runtime_logic.drawio)
- P0／P1 工程紀錄與後續工作。<br>
  P0 and P1 engineering record and follow-up work. [Project status notes](docs/Remaining_Work_P0_P1.md)
