# M5 异常结果说明

- 批次时间：1710000120
- 四类必做规则是否均运行：是（R1 位置缺失、R2 数据延迟、R3 重复记录、R4 航向越界均实现并运行）
- 告警总数及按类型统计：共 5 条
  - POSITION_MISSING：1 条（HIGH）
  - DATA_DELAYED：1 条（MEDIUM）
  - DUPLICATE_RECORD：2 条（MEDIUM）
  - HEADING_OUT_OF_RANGE：1 条（MEDIUM）
- HIGH/MEDIUM 数量：HIGH=1，MEDIUM=4
- 正常记录是否被误报：否。`780abc`（batch_time-record_time=10 秒、位置完整、heading=88.0）无任何告警，`display_status=NORMAL`。
- heading=360 与 heading 为空的处理：`780bbb` 的 heading=360.0 按越界触发 HEADING_OUT_OF_RANGE；`780def` 的 heading 为空（缺失）不触发该规则，`heading_valid=True`。
- 字段缺失、帧验证失败、来源真实性三者的区别：
  - 字段缺失：由 `validity_flags` 有效位为 0 表示（如 `780def` 的 lat 缺失），对应 R1 位置缺失告警；
  - 帧验证失败：只有帧未通过接收检查（长度/头字段/校验和/保留位/标志一致性）才记录 FRAME_VALIDATION_ERROR；
  - 来源真实性：`message_valid` 只说明帧通过课程格式与校验检查，不代表来源真实、安全或业务可信。

## 质量态势合成规则

存在 HIGH 时 `display_status=ERROR`；无 HIGH 但有 MEDIUM 时为 WARNING；无告警时为 NORMAL。`780def`（位置缺失）为 ERROR；`000001`（延迟）、`780aaa`×2（重复）、`780bbb`（航向越界）为 WARNING。
