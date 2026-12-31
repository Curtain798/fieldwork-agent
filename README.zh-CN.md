# Fieldwork Agent 商业分析助手

[English](README.md) · [版本复盘全文](docs/release-review.md) · [分析方法与反例](docs/methods.md) · [自动验证](https://github.com/Curtain798/fieldwork-agent/actions/workflows/verify.yml)

**新版 AI 助手的试用转付费率从 37% 降到 32%，现在该回滚吗？**

先暂缓扩大流量，排查失败请求。模拟数据中，两个版本各有 100 个观察满七天的试用账号。按渠道和试用前是否使用过免费版分组后，四组付费率都上升了。免费版老用户占比却从 70% 降到了 30%。

![模拟版本案例。组内改善贡献 7 个百分点，用户构成变化贡献负 12 个百分点，合计下降 5 个百分点。每百次使用的失败次数从 2 增至 7。](docs/release.svg)

Agent 发现失败率上升后会继续查到分组和事件。**直达渠道、此前没用过免费版**的用户，失败次数从 1/40 变成 7/80。若按原先的失败率，80 次使用预计失败 2 次，实际多了 5 次。可以从 [E0315](examples/trials.csv#L316) 和 [E0547](examples/trials.csv#L548) 查起。两名用户后来都付了费，仅凭这些记录无法认定新版导致了流失。

## 启动

需要带 SQLite 的 Python 3.10 或更高版本。默认可以断网运行，无需安装第三方包或申请 API 密钥。

**Windows** 可[下载源码压缩包](https://github.com/Curtain798/fieldwork-agent/archive/refs/heads/main.zip)，解压后双击 `start-windows.cmd`。其他系统可在终端运行以下命令，必要时把 `python` 换成 `python3`。

```sh
git clone https://github.com/Curtain798/fieldwork-agent.git
cd fieldwork-agent
python -m fieldwork serve --open
```

首页会自动跑一遍模拟复盘。点「证据明细」核对分子、分母和原始编号，点「执行记录」查看分析步骤。可将结果保存为离线 HTML 报告或 JSON。按 Ctrl+C 停止服务。

## 换个问题试试

| 问题 | 可核对的答案 |
| --- | --- |
| [两个群体都进步了吗？](docs/funnel.md) | 新客从 10% 到 13.33%，回访客从 80% 到 90%。回访客占比从 50% 降到 10%，整体从 45% 降到 21%，下降 24 个百分点。 |
| 调回原有客群占比呢？ | 固定后期各组转化率，结果约为 51.67%。这是情景假设。可拖动滑块比较其他占比，导出时保留提问对应的结果。 |
| [报告中的 150 是多少钱？](docs/document.md) | [原表第 1 页](examples/quarterly-brief.pdf)表头为 USD thousands，第 3 行第 2 列的 150 代表 150,000 美元。 |
| 是营销活动导致回访客减少吗？ | 证据不足。需要活动曝光、渠道来源和可比对照。不能用另一份季度报告替代这些记录。 |

```sh
python -m fieldwork ask "新版 AI 助手试用转付费率下降了，要回滚吗？" --format html --out review.html
python -m fieldwork ask "如果回访客占比是40%呢？" --format json
python -m fieldwork ask "报告中的 150 是多少钱？"
```

## 导入自己的数据

每个工作区都提供样例。按样例列名准备 UTF-8 文件，每份最多 4 MB。点击「导入本地数据」，也可以替换下面命令中的路径和日期。

```sh
python -m fieldwork ask "每百次使用失败数和退款率变了吗？" --case trials --input examples/trials.csv --as-of 2026-06-01T00:00:00Z
python -m fieldwork ask "转化率降了多少？" --case funnel --input examples/funnel.csv --baseline before --compare after --audit examples/funnel.evidence.json
python -m fieldwork ask "报告中第二季度收入是多少？" --case document --input examples/quarterly.evidence.json --pdf examples/quarterly-brief.pdf
```

- [版本决策](docs/trials.md)使用账号事件 CSV。需要首次试用前的使用历史和明确的 UTC 截止时刻，截止时刻本身不计入。按版本名字典序比较，建议使用 `v01`、`v02`。分层缺失或每格不足 10 个账号时，暂停计算标准化贡献。
- [转化分析](docs/funnel.md)使用分组互斥的两期人数。可附上同一份 CSV 生成的 [Funnel Audit](https://github.com/Curtain798/fieldwork-analytics/tree/main/funnel-audit) 结果核算。某期总访客为零时，程序停止计算。
- [报表溯源](docs/document.md)读取 [PDF Atlas](https://github.com/Curtain798/fieldwork-analytics/tree/main/pdf-atlas) 导出的证据 JSON。原始 PDF 需先解析。命令行可附加 `--pdf` 校验原文件指纹。

本机服务只监听回环地址。导入内容和历史提问保存在会话内存中，刷新页面即可清空。报告可能包含问题、事件编号和原文，分享前请检查。

## 验证与边界

默认使用中英文规则识别问题。也可选用[本机 Ollama 模型](docs/methods.md#optional-intent-routing)选择分析工具。计算由 Python 和 SQLite 完成。支持范围限于上述三类数据，复杂问法仍可能被误读。做业务决策前请核对来源、分母和观察期。

```sh
python -m fieldwork check
python -m unittest discover -s tests -v
```

仓库只附模拟数据。参阅[质量下钻方法](docs/diagnostics.md)、[失败案例与修复](docs/methods.md)及[样例来源](NOTICE.md)。
