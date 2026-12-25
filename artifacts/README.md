# Saved run artifacts

This directory contains the four canonical saved runs and a `superseded/` archive of earlier diagnostic and frozen runs. Only the canonical directories feed `make verify`, `make report`, and `evidence/final-run-summary.json`; nothing in `superseded/` is used as a headline result or as an input to the v1/v2 comparison.

Directory digest definition: SHA-256 over sorted `relative_path\0file_sha256\n` lines for every file in the directory. Exact per-file hashes are also recorded in `evidence/MANIFEST.json`.

## Canonical runs

| Directory | Run ID | Split / version | Answers OK | Errors | Predictions | Joint F1 | Files | Directory SHA-256 |
|---|---|---|---:|---:|---:|---:|---:|---|
| `v1-development-corrected-final` | `1d30770a-933b-4982-83be-875d24c02682` | development / v1 | 22/40 | 18 | 201 | 0.665511 | 10 | `25b110cf3cac45cf903721b5ba454d552f796bf92af4d7b5bc20a064792abdd5` |
| `v2-development-corrected-final` | `4ade6dff-2f02-40b3-8b25-72985c0ca141` | development / v2 | 26/40 | 14 | 231 | 0.714992 | 10 | `c7bb9e4970aad0104a18469ddad47e6918bf96bd3f9352b26d912ff17961d91c` |
| `v1-check-corrected-final` | `cbcc20f2-b4c8-4c2d-8718-76bd3a69002a` | check / v1 | 5/10 | 5 | 44 | null (held-out labels) | 10 | `8a9244977b28493ed87459e25644fd7105d55a6f73e3d65240d4f10a832be985` |
| `v2-check-corrected-final` | `2f8469ef-e735-4eee-bb01-9b9a8dff7865` | check / v2 | 9/10 | 1 | 83 | null (held-out labels) | 10 | `0f91d870f080d50193ace4b32f9a222db06be4b09e35ca2d216e9252e6d7f329` |

## Superseded runs

All directories below are preserved failure/diagnostic evidence. They are excluded from the canonical summary, comparison and feature claims.

| Directory | Run ID | Started (UTC) | Result | Description | Directory SHA-256 |
|---|---|---|---|---|---|
| `superseded/diagnosis-smoke-A02-serial` | `5a84f75a-55d5-4c60-b3a9-3faa9619a81c` | 2026-10-19 13:55 | 0/1 OK, 0 predictions | Diagnostic smoke isolating A02 after a concurrent second-turn timeout. | `1d56d7447589da8c98fe54ede036e1dd9e29dd969d64cf66673473ce7cfea4dc` |
| `superseded/diagnosis-smoke-v1` | `d6aaa8f2-f0e1-4fb3-9a5d-c7e7aa8e7392` | 2026-10-19 13:44 | 0/3 OK, 0 predictions | Diagnostic smoke after minimal reasoning and output-token-cap changes. | `5057eab3b96318a358c952b94f07d77e1250d376d7f93977518b5dbf78da02bd` |
| `superseded/diagnosis-smoke-v1-fixed` | `e3c80247-c72f-4b05-807b-5680f1879346` | 2026-10-19 13:51 | 2/3 OK, 32 predictions | Quote localization and compact second-turn request diagnostic. | `98309dc352367f26291c304f9d3f73c488c48dbbe049749f7a1af0c9314f4cbb` |
| `superseded/diagnosis-smoke-v1-fixed-2500` | `1e43c88f-d5b9-4921-926a-275014068068` | 2026-10-19 13:54 | 2/3 OK, 32 predictions | Diagnostic after lowering the completion budget to 2500 tokens. | `9045c704c8407c542f495a329a5be0cf18cc9a8eb2f0a66c5d3b8a1bc1d2ec47` |
| `superseded/diagnosis-smoke-v1-turn-gated` | `e2977432-f616-4be5-bce7-6d4f324ba662` | 2026-10-19 14:22 | 3/3 OK, 49 predictions | Diagnostic for serialized post-tool completion turns. | `cde1c3643c04ee962f24f42fdc9c3dc9b526cdf434e681700722f3ed1b3f79c6` |
| `superseded/diagnosis-smoke-v1-valid` | `c9d54086-7f56-42e2-8ad7-2aa134ac6f8f` | 2026-10-19 13:59 | 3/3 OK, 49 predictions | Diagnostic for reason normalization after malformed explanation. | `03ec83736b7b572449bd08330714dc8160264897a458c951eaba67ed65e3318b` |
| `superseded/diagnosis-smoke-v1-valid-2000` | `4bab7a3c-7093-49a1-b151-1d62d75a6f7f` | 2026-10-19 14:09 | 3/3 OK, 49 predictions | Diagnostic after lowering the completion budget to 2000 tokens. | `cc161f0b602de82fa1c7563d5a534f51de6979a34219a9d20879d407f1a2c00f` |
| `superseded/smoke-v1-A01` | `a5a7feab-02df-4951-8c53-93184e347bb8` | 2026-10-19 12:23 | 1/1 OK, 0 predictions | Initial one-answer smoke. | `86b459724e934f484033864cf9a06510878e2d3ffa19f6a3302f260dbf01dade` |
| `superseded/v1-check` | `200802cf-9bc8-4186-ae9a-9a95533fbf8d` | 2026-10-19 12:57 | 6/10 OK, 0 predictions | First early check attempt before the corrected source revision. | `a03c2492550df919f162afd58f2c4bffa702ad335d5250fb46994177689e31d1` |
| `superseded/v1-check-final` | `93af5381-5900-43f5-8543-29e32e1ee64f` | 2026-10-19 17:36 | 9/10 OK, 143 predictions | Earlier frozen v1 check before shared validation fixes. | `11c225dd6056967a95e43e042699befc5cf69f927163dcdfc1b0b00a02268c5c` |
| `superseded/v1-development` | `0cd3dd45-2a1c-41bb-9962-9eba33358ac6` | 2026-10-19 12:30 | 0/40 OK, 0 predictions | Initial 40-answer v1 run; all answers timed out. | `56189111606a850284841bf85bebc506bcdd957bfbe25cf90d9a3c26e8f51250` |
| `superseded/v1-development-corrected` | `ec01ca09-4d16-4261-916f-0902d16b2e89` | 2026-10-19 21:16 | 18/40 OK, 162 predictions | First corrected v1 development attempt; trace-window verifier failed after provider outputs were saved. | `c86800b0219c3455c32fef05fc8cd39e6ff04ef4ac2eb5d7092f8fcf624911f0` |
| `superseded/v1-development-final` | `24f3bc72-7e77-4924-9d27-6dca044b6c1c` | 2026-10-19 14:00 | 0/40 OK, 0 predictions | Root-cause runtime fixes attempt; timed out. | `58f49c393190d5e3143397bc6c13d61a084964aae6010c6e40b673e09a7229d4` |
| `superseded/v1-development-final-2000` | `b5a0ac92-e856-45b2-8ef0-f9466e12460f` | 2026-10-19 14:10 | 0/40 OK, 0 predictions | 2000-token cap attempt; timed out. | `3b2118189fe1a832ac791da086567d79a1eee523aa20debaf198c30d4920e480` |
| `superseded/v1-development-final-turn-gated` | `8cb56eec-6c54-4eab-aba2-317bee75d451` | 2026-10-19 14:24 | 37/40 OK, 605 predictions | Earlier frozen v1 development run with 37/40 answers OK; source of the v1 over-extraction analysis. | `cee3230051f2f8701e56cb9a916fffbf00c42305e659c7ead2807a4a94be4354` |
| `superseded/v1-development-rerun` | `30beb6e6-a7e3-4a2b-8a15-9f682b3cd076` | 2026-10-19 12:41 | 0/40 OK, 0 predictions | Early rerun with trace throttling; timed out. | `4d040baaa0525689b197dea8e5056a5d8b0bbc2eb6aedd9c7a2989ce29f84117` |
| `superseded/v1-escalation-3` | `23b3e271-2677-4969-bf53-3790665c6b1a` | 2026-10-19 12:36 | 2/3 OK, 0 predictions | Early three-answer escalation after full-split timeouts. | `e9d8af5e7ca97b6633d28bae318883400cfa260d3d58aa9183039eb0fa6d80fa` |
| `superseded/v1-smoke-compact` | `c2a4f339-e77c-463f-b1b0-6dd8a4b52f3c` | 2026-10-19 12:48 | 1/1 OK, 0 predictions | Provider payload compaction diagnostic. | `b21fe83420a14897096eab37ff73b475842e01e7f7ba1e38f2f52057f8fd0d4a` |
| `superseded/v2-check` | `ea08c511-28fb-4f69-a8ac-bc963417673b` | 2026-10-19 12:58 | 2/10 OK, 0 predictions | First early v2 check attempt before the corrected source revision. | `c639925784c082b6adee35938a044feb64412392e1cbceb9c4c1e3051af4439b` |
| `superseded/v2-check-final` | `a58a7b95-2784-4184-abd5-2161a9386028` | 2026-10-19 17:41 | 7/10 OK, 117 predictions | Earlier frozen v2 check before shared validation fixes. | `a471617a6c1ae349ca7a24233e7db5c6983ad9a7ba0ee3e8c5668be35d2b13b2` |
| `superseded/v2-development` | `916ec3da-3b4a-49e2-9fd7-1efa4386ca0e` | 2026-10-19 12:51 | 0/40 OK, 0 predictions | Early full v2 run; timed out. | `18dec6f3cd93360aa6440bdd1a451f0d1b3cb1c121caf820d22fd0683bd78a28` |
| `superseded/v2-development-final` | `5a64e5ff-d1e4-4e49-8175-e2c3617c26cb` | 2026-10-19 17:18 | 37/40 OK, 610 predictions | Earlier frozen v2 development run with 37/40 answers OK; historical verifier error retained. | `ff4bb8a5804fc0b53263a5f2ba6f9d07036a933d7952b4f7ef6b8f616419a5bb` |
| `superseded/v2-smoke` | `10c4da2b-8e80-42e7-aa06-a203d213d343` | 2026-10-19 12:50 | 1/1 OK, 0 predictions | Targeted v2 extraction-obligation prompt smoke. | `8d144ff404a3a42a77f24ae18614f858b03777e10bfab7eb39abaf78e3554aef` |

