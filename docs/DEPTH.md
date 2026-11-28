# 模块与边界

领域 AI/ML / 传统ML。本班覆膜封面最多进入三张抽检单，每张按实际破检册数耗额。模型是高斯朴素贝叶斯。

## 功能模块

| 模块 | 职责 | 子包 | 核心源码 | 独立验证 |
| --- | --- | --- | --- | --- |
| M1 | 单据接收与隔离 | bind_lot_cards | `src/bindroom/bind_lot_cards/service.py` `src/bindroom/bind_lot_cards/contracts.py` | `tests/test_bind_lot_cards.py` |
| M2 | 时点修订与回执切片 | signature_clock | `src/bindroom/signature_clock/service.py` `src/bindroom/signature_clock/contracts.py` | `tests/test_signature_clock.py` |
| M3 | 信号编码与样本分布 | spine_features | `src/bindroom/spine_features/service.py` `src/bindroom/spine_features/contracts.py` | `tests/test_spine_features.py` |
| M4 | 模型训练和单据估值 | crack_bayes | `src/bindroom/crack_bayes/service.py` `src/bindroom/crack_bayes/contracts.py` | `tests/test_crack_bayes.py` |
| M5 | 基线回验与拒识 | pulltest_replay | `src/bindroom/pulltest_replay/service.py` `src/bindroom/pulltest_replay/contracts.py` | `tests/test_pulltest_replay.py` |
| M6 | 工位和容量分派 | bind_probe | `src/bindroom/bind_probe/service.py` `src/bindroom/bind_probe/contracts.py` | `tests/test_bind_probe.py` |
| M7 | 渠道会计和历史效果回放 | bind_balance | `src/bindroom/bind_balance/service.py` `src/bindroom/bind_balance/contracts.py` | `tests/test_bind_balance.py` |
| M8 | 签发事务、重试与归档 | imprint_register | `src/bindroom/imprint_register/service.py` `src/bindroom/imprint_register/contracts.py` | `tests/test_imprint_register.py` |

## 边界复核

| 编号 | 业务或模型后果 | 处理位置 | 验证用例 |
| --- | --- | --- | --- |
| TRAP-31 | 非有限标签会污染拟合 | `src/bindroom/crack_bayes/service.py` | `tests/test_crack_bayes.py::test_trap_31_nonfinite_training_target_is_rejected` |
| TRAP-32 | 常量读数导致缩放除零 | `src/bindroom/spine_features/service.py` | `tests/test_spine_features.py::test_trap_32_constant_signal_keeps_nonzero_scale` |
| TRAP-37 | 缺失和真实中位数不可混成一类 | `src/bindroom/spine_features/service.py` | `tests/test_spine_features.py::test_trap_37_missing_flag_has_its_own_feature` |
| TRAP-41 | 未来修订污染当时计划 | `src/bindroom/signature_clock/service.py` | `tests/test_signature_clock.py::test_trap_41_future_revision_is_not_visible` |
| TRAP-42 | 未成熟标签进训练窗 | `src/bindroom/signature_clock/service.py` | `tests/test_signature_clock.py::test_trap_42_training_label_at_cutoff_is_mature` |
| TRAP-43 | 未知类别静默自动派工 | `src/bindroom/pulltest_replay/service.py` | `tests/test_pulltest_replay.py::test_trap_43_unknown_cohort_cannot_be_automatically_dispatched` |
| TRAP-44 | 空校准桶显示假零 | `src/bindroom/pulltest_replay/service.py` | `tests/test_pulltest_replay.py::test_trap_44_empty_reliability_bins_have_no_fake_zero` |
| TRAP-51 | 相同冻结窗重复拟合漂移 | `src/bindroom/crack_bayes/service.py` | `tests/test_crack_bayes.py::test_trap_51_retraining_same_frozen_window_is_reproducible` |
| TRAP-54 | 批推理顺序影响个单结果 | `src/bindroom/crack_bayes/service.py` | `tests/test_crack_bayes.py::test_trap_54_batch_order_does_not_change_a_forecast` |
| TRAP-19 | 裁决顺序随输入排序变化 | `src/bindroom/bind_probe/service.py` | `tests/test_bind_probe.py::test_trap_19_priority_is_order_independent` |
| TRAP-23 | 隔离窗边界被重复归档 | `src/bindroom/signature_clock/service.py` | `tests/test_signature_clock.py::test_trap_23_embargo_membership_is_half_open` |
| TRAP-26 | 旧版本覆盖签发 | `src/bindroom/imprint_register/service.py` | `tests/test_imprint_register.py::test_trap_26_stale_version_preserves_signed_document` |
