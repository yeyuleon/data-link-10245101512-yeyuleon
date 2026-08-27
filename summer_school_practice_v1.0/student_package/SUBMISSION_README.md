# M6 综合运行说明

## 基本信息

- 姓名：唐自远
- 学号：10245101512
- GitHub用户名：yeyuleon
- Python版本：3.12.13（项目独立 `.venv`）
- 是否使用SQLite：是
- M4候选来源：学校预生成候选（`reference/pre_generated_mapping_candidate.csv`），经人工核验后形成正式映射

## 安装与运行

先按课程包 `environment/README_environment.md` 建立独立 `.venv`。在课程包根目录清空 `student_package/output/` 后执行：

```powershell
.\.venv\Scripts\python.exe student_package\src_skeleton\run_all.py
```

真实 OpenSky 快照验证（M2–M3 扩展实验，输出到 `output/opensky_experiment/`）：

```powershell
.\.venv\Scripts\python.exe student_package\src_skeleton\run_opensky_experiment.py
```

## 程序入口

统一入口为 `student_package/src_skeleton/run_all.py`，调用顺序：

1. `parse()`：读取 `data/raw_states.json`，解析 OpenSky 状态向量并输出 `parsed_states.csv`；
2. `encode()`：对满足必需字段的记录按 TeachingLink 规范封装 41 字节帧，输出 `encoded_messages.bin`；
3. `decode_validate()`：接收端逐帧解码校验，输出 `decoded_partner_states.csv`、`roundtrip_report.csv`、`validation_log.csv`；
4. `build_tracks()`：批量解码 `partner_messages_multitime.bin`，输出 `decoded_multitime.csv`、`track_table.csv`、`current_situation.csv`，并选做 SQLite（`states.db`）与轨迹图（`track_plot.png`）；
5. `map_unified()`：按人工核验映射表生成 `llm_mapping_candidate.csv`、`verified_mapping_table.csv`、`unified_situation.ndjson`；
6. `check_quality()`：执行四类固定规则，输出 `alert_log.csv`、`quality_situation.csv`；
7. `export_results()`：汇总 `pipeline_summary.json`。

## 输入文件

- `data/raw_states.json`：固定教学样例（5 条状态向量，含边界值、空值和错误）
- `data/partner_messages_multitime.bin`：3 目标 × 3 时间片共 9 帧（369 字节）
- `data/m4/partner_current_situation.csv`：TeachingLink 当前态势（3 目标）
- `data/m5/anomaly_cases.csv` + `data/m5/anomaly_rules.csv`：一致性检查混合数据
- `data/opensky_real/normalized_state_vectors.csv`：71 条真实 OpenSky 快照（扩展实验）
- `reference/pre_generated_mapping_candidate.csv`：M4 预生成候选
- `schema/*`、`templates/*`：字段字典、协议规范与输出模板

## 输出文件

- 结构化解析：`parsed_states.csv`
- 消息编解码：`encoded_messages.bin`、`decoded_partner_states.csv`、`validation_log.csv`、`roundtrip_report.csv`
- 航迹与当前态势：`decoded_multitime.csv`、`track_table.csv`、`current_situation.csv`
- SQLite（选做）：`states.db`、`sqlite_query_result.csv`、`track_plot.png`
- 映射与统一消息：`llm_mapping_candidate.csv`、`verified_mapping_table.csv`、`unified_situation.ndjson`
- 一致性检查：`alert_log.csv`、`quality_situation.csv`
- 汇总：`pipeline_summary.json`
- 扩展实验（`output/opensky_experiment/`）：`selected_source_states.csv`、`transmitted_frames.bin`、`transmission_log.csv`、`decoded_states.csv`、`receiver_situation_initial.csv`、`receiver_situation_final.csv`、`received_states.db`、`precision_error_report.csv`、`experiment_summary.json`

## 实验结果

- 教学样例：5 条源记录解析，3 条满足必需字段并封装为 3 帧（123 字节）；3 帧全部解码有效；2 条故意错误（时间缺失、航向 360）被记录到 `validation_log.csv`，未中断程序。
- 多时刻消息：9 帧全部解码有效，按 `target_id` 生成 3 条航迹（每目标 3 个时间片，`track_sequence_no` 从 1 连续编号）；当前态势每目标 1 条；SQLite 写入 9 条并可重新读取。
- 统一映射：6 条统一消息（OpenSky 3 + TeachingLink 3），同一目标两来源关键字段一致；`llm_mapping_candidate.csv` 8 条候选全部经过人工核验，`verified_mapping_table.csv` 30 条正式映射。
- 一致性检查：6 条异常样例产生 5 条告警（1 HIGH + 4 MEDIUM），正常记录 `780abc` 无误报。
- 真实数据验证：71 条 OpenSky 快照全部解析成功，封装 71 帧并全部解码有效，形成 24 个目标的最终态势，SQLite 入库 71 条，精度误差均在 1 个量化单位内。

## 已知限制

- TeachingLink 是学校自定义教学协议，不对应 ASTERIX、ADS-B/Mode-S、Link 16 或任何行业标准；`message_valid` 只表示帧通过课程格式与校验检查，不代表来源真实或安全。
- 本实践为离线数据处理，不涉及底层信号解码、真实网络通信、多传感器融合或实时 API 访问；OpenSky 快照已冻结在仓库内。
- SQLite 持久化与轨迹图为选做；CSV 主链路可独立完成全部模块。
- M4 大模型仅用于生成映射候选，最终映射由学生依据字段定义人工核验；展示与讲解需要本人能够复述核验依据。

## 最终提交信息

- 仓库链接：git@github.com:yeyuleon/data-link-10245101512-yeyuleon.git
- 最终commit ID：06b129105da0f5adbc6536d61ab197b024d2c705
- 最后检查日期：2026-08-27
