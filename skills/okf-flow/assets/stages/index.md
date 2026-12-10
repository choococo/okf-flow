---
type: index
id: index
title: okf-flow Stage Playbooks Index
okf_version: "0.3"
updated_at: 2026-12-09
tags: [okf-flow, stages, playbooks]
---

# okf-flow 阶段 Playbook 索引

按当前所在阶段渐进式加载对应节点（禁止一次塞入全部阶段规则）。

## 开发轨道（`track: dev`）

- [[G1|G1 需求理解]] → [[G2|G2 方案设计]] → [[G3|G3 编码实现]] → [[G4|G4 单测验收]]
- [[P5|P5 独立评审]] → [[P6|P6 测试方案]] → [[P7|P7 执行验证]] → [[P8|P8 提测发布]] → [[P11|P11 上线观察（可选）]]

## 只读排查轨道（`track: debug`）

- [[O1|O1 只读取证]] → [[O2|O2 排查结论]]（需要修代码时通过 `promote` 升级至 [[G1|G1]]）
