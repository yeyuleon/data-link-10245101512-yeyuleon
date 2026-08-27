# M1 系统处理流程图

## 完整处理链（输入 → 输出）

```
OpenSky 离线数据 (student_package/data/raw_states.json：批次 time + states 数组)
        │  输入：外部原始数据（数组元素，非态势表、非 TeachingLink 帧）
        ▼
发送方解析与内部状态
  - 按 schema/opensky_field_dictionary.csv 索引解析为结构化字段
  - 生成 target_id、timestamp（优先 time_position，回退 last_contact）
  - 记录高度来源（气压优先，回退几何）与 timestamp_source
  - 区分"内部状态"与"传输帧"（内部状态带类型/单位/可空语义，不绑定字节序）
        │  输入：原始数组元素 → 输出：发送方内部结构化记录
        ▼
教学消息封装（M2：41 字节 TeachingLink 位置状态帧）
  - magic=0x4453 / version=1 / message_type=1 / message_length=41
  - target_id(uint24) / callsign(ASCII,8) / timestamp(uint32) / message_seq(uint16)
  - 定点编码：经纬度 22 位、高度/速度/航向/垂直速度（比例因子+偏置，Q 舍入）
  - status_flags(on_ground / altitude_is_geometric / timestamp_fallback)
  - validity_flags(bit0-bit6 各字段有效性；缺失=有效位0且占位0)
  - checksum = 前 39 字节之和 mod 65536
        │  输入：内部结构化记录 → 输出：41 字节在线传输字节串
        ▼
模拟传输（逐帧写入/读取二进制，可含长度错误、损坏帧等异常）
        │  输入：41 字节帧 → 输出：接收到的字节串
        ▼
接收方解封与校验
  - 依次检查：长度(41)、magic、version、message_type、message_length、checksum
  - 经纬度容器最高 2 位与两个标志字节保留位必须为 0
  - 有效位与占位字节一致性；必需字段 target_id/timestamp
  - 非法帧记录错误（validation_log），不导致程序崩溃
        │  输入：接收字节串 → 输出：接收方内部记录 + message_valid
        ▼
CSV / SQLite（SQLite 为选做持久化）
  - CSV：顺序可读的解析/解码记录，便于人工核对
  - SQLite：state_record 表，支持按目标查询与去重
        │  输入：接收方内部记录 → 输出：持久化行
        ▼
航迹与当前态势（M3）
  - 按 target_id 分组、按 timestamp 升序生成 track_sequence_no（从 1 开始）
  - 每个目标保留时间最新的可接受记录 → 当前态势
        │  输入：接收方记录流 → 输出：track_table / current_situation
        ▼
语义映射与一致性检查（M4 / M5）
  - OpenSky 与 TeachingLink 映射到统一态势模型（人工核验映射表）
  - 固定规则识别缺失、延迟、重复、越界并生成告警与质量态势
        │  输入：当前态势 + 映射规则 → 输出：统一消息、告警日志、质量态势
        ▼
态势结果与告警（unified_situation.ndjson / alert_log / quality_situation）
```

## 三类数据对象

| 类别 | 形态 | 说明 |
|---|---|---|
| 外部原始数据 | `raw_states.json` 数组元素 | OpenSky 离线快照，按固定索引排列，非态势表、非帧 |
| 传输帧（线上教学消息） | 41 字节 TeachingLink 帧 | 只含无符号整数、比例因子和偏置，无浮点、无单位语义 |
| 接收方内部记录 | 结构化字段 + `message_valid` | 解封校验后还原，含业务单位、有效性与验证结果 |

## 自查

- [x] 区分外部原始数据、传输帧和接收方内部记录
- [x] 覆盖发送、传输、接收、存储、航迹、映射和检查
- [x] TeachingLink 仅作为学校自定义教学协议说明，不描述为真实装备或行业标准协议
