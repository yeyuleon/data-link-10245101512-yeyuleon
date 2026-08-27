# 实验结果目录（查看指南）

本目录存放 M1–M6 的实验结果。为了方便查看，已按模块整理成 `M1/` ~ `M6/` 子文件夹（内容为**查看用副本**）。

## 目录结构

| 文件夹 | 内容 |
|---|---|
| `M1/` | 系统处理流程图（png/md）与接口、通信与风险说明 |
| `M2/` | 解析表、编码帧、解码结果、错误日志、往返误差报告 |
| `M3/` | 批量解码、航迹表、当前态势、SQLite、轨迹图；`opensky_experiment/` 子目录含真实数据验证的 9 个输出 |
| `M4/` | 映射候选、人工核验映射表、统一消息 NDJSON、核验说明 |
| `M5/` | 告警日志、质量态势、异常结果说明 |
| `M6/` | 流水线汇总、5 页展示 PDF、综合运行说明 |
| `opensky_experiment/` | 真实 OpenSky 数据扩展实验的全部输出（同一份内容也放在 `M3/opensky_experiment/` 方便按模块查看） |

## 重要说明

- **根目录的文件是官方检查要求的交付物**（`check_student_submission.py --strict` 按 `output/` 根目录检查），程序 `run_all.py` 每次运行都会在根目录重新生成，请勿手工删除。
- `M1/` ~ `M6/` 子文件夹只是整理后的副本，方便人工查看；如果副本和根目录不一致，以根目录最新生成的为准，或重新运行 `run_all.py` 同步。
- `M1_system.md` 是 M1 早期的文字草稿（保留备查），正式交付物以 `docs/` 和 `output/M1/` 为准。
- 所有 CSV、NDJSON 均为 UTF-8（CSV 带 BOM，可直接用 Excel 打开）；二进制帧用 `Format-Hex` 或十六进制编辑器查看。

## 重新生成

```powershell
.\.venv\Scripts\python.exe student_package\src_skeleton\run_all.py
.\.venv\Scripts\python.exe student_package\src_skeleton\run_opensky_experiment.py
```

生成后如需同步子文件夹，可重新执行整理脚本（把根目录文件复制到对应模块文件夹）。
