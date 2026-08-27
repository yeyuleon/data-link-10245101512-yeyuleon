# M4 AI 辅助映射核验说明

## 候选来源

学校预生成候选：`student_package/reference/pre_generated_mapping_candidate.csv`（共 8 条），已原样记录到 `output/llm_mapping_candidate.csv`。候选只作为辅助，不作为最终答案。

## 使用的提示或候选文件

- 候选文件：`reference/pre_generated_mapping_candidate.csv`
- 提示模板：`prompts/m4_mapping_prompt_template.md`
- 权威依据：`schema/source_field_definitions.md`、`schema/teaching_message_spec.md`、`schema/opensky_field_dictionary.csv`、`schema/partner_field_dictionary.csv`
- 统一模型：`schema/unified_model.json`

## 发现的字段、单位、层次、有效性或来源问题

1. **经纬度层次交换**：候选把 TeachingLink 的 `latitude_code+bit0` 映射到 `position.lon`、`longitude_code+bit1` 映射到 `position.lat`。实际 `latitude_code` 按 22 位纬度公式恢复后应进入 `position.lat`，经度同理进入 `position.lon`，已修正。
2. **高度物理偏置遗漏**：候选写"有效时 code 乘 1 米"，实际规范为 `altitude_code-1000`（物理偏置 1000 米），已修正。
3. **`time_valid` 语义错误**：候选把 `status_flags.bit2=1` 解释为 `time_valid=false`。实际 bit2 是 `timestamp_fallback`（时间回退），回退不等于时间无效；`time_valid` 取决于 `timestamp>0` 且帧接收通过，已修正。
4. **有效性位未落实**：callsign 必须结合 `validity_flags.bit6`；协议整数 0 不能自动解释为缺失或物理 0，必须由有效位决定，已落实。

## 人工修订依据

- 统一字段与来源规则以 `source_field_definitions.md` 为准（track_id、timestamp、time_source、callsign、位置、运动、状态、质量字段逐项核对）。
- 定点恢复公式与标志位以 `teaching_message_spec.md` 为准：纬度 `code/(2^22-1)*180-90`、经度 `code/(2^22-1)*360-180`、高度 `code-1000`、速度 `code*0.1`、航向 `code*0.01`、垂直速度 `code*0.01-327.68`；`status_flags.bit0/1/2`、`validity_flags.bit0-bit6`。
- 输出表头与列名以 `templates/mapping_table.csv` 和 `unified_model.json` 为准。

## 正常样例验证结果

`000001`（TeachingLink 编码值与 OpenSky 源值对照）：lat≈0.02002、lon≈0.02004、alt=20.0 m、speed=20.0 m/s、heading=90.0°、vertical_rate=0.0 m/s，两来源统一消息关键字段一致；`time_source=position_time`、`alt_type=barometric`、`message_valid=true`。

## 真实零值与缺失值样例验证结果

- **真实零值**：`000001` 的 `speed_code=0`、`heading_code=0`、`vertical_rate_code=32768`（对应 0.0 m/s）在有效位为 1 时均恢复为真实物理值 0，未与"缺失"混淆；`altitude_code=1020 → 20.0 m`。
- **字段缺失**：`780def` 的纬/经有效位为 0，统一消息中 `position.lat/lon=null`、`position_valid=false`；高度有效位为 1，`alt=7400.0 m`、`alt_type=geometric` 正确保留。

## 不应由大模型自行决定的内容

最终正式映射规则、单位/偏置修正、`null` 策略、`alt_type`/`time_source`/`message_valid` 语义、`verified` 结论以及提交结论，均由学生依据权威字段定义人工核验决定；大模型只生成候选，不生成最终代码，也不替代人工核验。
