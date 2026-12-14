# 发布到网易DD与新手盒子（发布联动流程）

Use this reference whenever the task is "推送发布 / 发版 / 发布新版本" for a QFX addon.
A CurseForge upload or a GitHub Release alone is **not** a complete release: 网易DD has no
CurseForge auto-sync, and 新手盒子 only auto-syncs projects that carry a CurseForge tag.

权威清单与项目映射：`D:\我发布的插件\群飞轩整合包\tools\PUBLISH_TARGETS.md`。
本文记录该工作流的判断方法、命令和读回要求，供任意 QFX 插件复用。

## 0. 判断顺序

1. 本地包是不是最新版本？TOC `## Version:`、`## Interface:`、ZIP 结构与 CRC 必须与仓库最新 release/tag 一致。**不要用旧包冒充新版本。**
2. 网易DD 有没有该项目条目？有就必须单独发布（DD 无 CF 自动同步）。
3. 新手盒子有没有该项目条目、是否带 CurseForge 标签？
   - `cf_sync_status=1` 且 `t_curse_id>0`：CF 更新后自动同步，**不要单独发**。
   - `cf_sync_status=0` 且 `t_curse_id=0`：必须单独发。
4. 两个平台都没有条目的项目，在结果里明确写"跳过（无平台条目）"，不要静默略过。

## 1. 平台版本字符串 ≠ TOC Interface

这是最容易出错的地方。平台的"适配版本"是**客户端 build 字符串**，不是 `## Interface:` 数字：

| 平台 | 字段 | 取值来源 | 示例 |
|---|---|---|---|
| 网易DD | `plugin.game_versions` | `fupload dd plugin game-versions --game-type 10001 --session <sid>` | `["12.1.7", "12.1.5"]` |
| 新手盒子 | `plugin.game_version_list` | `fupload newbee plugin game-versions`（正式服列表） | `["12.1.7", "12.1.5", "12.1.0", "12.0.7"]` |
| TOC | `## Interface:` | 客户端接口号 | `120007, 120100, 120105, 120107` |

- 填 `120107` 或 `16001` 会被平台拒绝；必须填 `12.1.7` / `v1.60` 这种字符串。
- 一次可列多个 build；只列 TOC 真正支持的版本，不要为了曝光乱加。
- 网易DD 的 `plugin versions` 读回接口有缓存，会短暂显示上一个版本；**以 `dd plugin list` 的 `version` 字段为准**。

## 2. 网易DD

- 配置目录：`tools/dd_publish/configs/`，统一入口：`tools/dd_publish/publish_all.py`
- 发布前修改配置：`package`、`version`、`plugin.game_versions`、`update_desc`（或 `update_desc_file`，DD 上限 1000 字符），并把 `enabled` 改成 `true`。
- 版本名在同插件内不能重复；沿用历史命名风格（例如 `QFXMythicTalents-0.9.5`）。

```powershell
# 只读检查：环境、DD 安装/进程、ZIP、TOC、SHA-256
python tools/dd_publish/dd_publish.py --check
# 只读：列出当前账号下所有 DD 插件（拿到 SN 与当前版本）
python tools/dd_publish/dd_publish.py --list
# 本地校验 + Fuploader dry-run（不上传）
python tools/dd_publish/publish_all.py --target <配置名> --dry-run
# 正式发布（会先 dry-run，再上传，再读回作者列表）
python tools/dd_publish/publish_all.py --target <配置名>
# 无人值守 / 计划任务：跳过交互确认
python tools/dd_publish/publish_all.py --target <配置名> --yes
```

- 会话前提：网易DD 客户端已安装并登录，必要时先打开一次插件/创作者页面让 WebView2 会话生效。
- 上传后脚本会自动读回作者列表；读回不到新版本时**不要重复上传同一版本**，去创作者中心确认。
- 运行记录写入 `tools/dd_publish/runs/`，包含环境、包 SHA-256、TOC 数量、dry-run/update 结果与读回结果。

## 3. 新手盒子

- 先判断 CF 标签：

```powershell
python tools/newbeebox_publish/check_cf_sync.py --json
```

- 配置目录：`tools/newbeebox_publish/configs/`，统一入口：`tools/newbeebox_publish/publish_all.py`
- 发布前修改配置：`package`、`version`、`changelog`（或 `changelog_file`）、`plugin.game_version_list`，并把 `enabled` 改成 `true`。
- 版本名在同项目内不能重复；沿用 `QFXTalents_x.y.z` 这类显示名风格。

```powershell
# 只读：登录态、包、mod_id、最新已发布版本、目标版本是否可发
python tools/newbeebox_publish/newbeebox_publish.py --check
# dry-run
python tools/newbeebox_publish/publish_all.py --target <配置名> --dry-run
# 正式发布
python tools/newbeebox_publish/publish_all.py --target <配置名>
# 无人值守
python tools/newbeebox_publish/publish_all.py --target <配置名> --yes
```

- 前提：新手盒子客户端已安装、已登录并保持运行。
- 上传后脚本会再次拉版本列表确认新版本出现；读回不到时去创作者中心确认，不要重传。
- 运行记录写入 `tools/newbeebox_publish/runs/`。

## 4. 发布后必须做的事

1. 把两个平台的 `enabled` 改回 `false`，并把 `note` 更新成"已发布 <版本>（日期）"，避免下次误发。
2. 用 `--dry-run` 再跑一次，确认输出是 `skipped`。
3. 独立读回一次（不要只信上传返回值）：
   - 网易DD：`dd plugin list` 里该 SN 的 `version` 等于新版本、`status=1`。
   - 新手盒子：`newbee plugin versions --id <mod_id>` 的第一条是新版本，`versions` 与配置一致。
4. 回复里列出：平台、项目、分支、版本、适配 build、读回结果；跳过的项目写原因。
5. 同一版本不要重复上传；DD 与新手盒子的版本名都不能重复。

## 5. 常见失败

| 现象 | 处理 |
|---|---|
| `desktop_session_unavailable`（DD） | 在 DD 客户端登录网易账号并打开一次插件页；仍失败则退出 DD 后重试 |
| `version already exists` | 换版本号；平台不允许覆盖同版本 |
| `game_versions` 校验失败 | 从 `dd plugin game-versions` / `newbee plugin game-versions` 的候选里选，别填接口号 |
| 新手盒子客户端未登录 | 启动并登录 NewBeeBox 后重试 |
| 包超过 300 MiB | 精简包内容（QFX 发布包不应带 changelog/备份/调试文件） |
| 上传成功但读回失败 | 到创作者中心确认，**不要重复上传同一版本** |

## 6. 已知项目映射（示例）

权威来源始终是 `configs/` 与 `PUBLISH_TARGETS.md`；下表只是当前快照：

| 项目 | 平台 | 标识 | 配置文件 |
|---|---|---|---|
| 群飞轩天赋推荐 | 网易DD 正式服 | SN `cedd5179f48947fa8e9713b42b8d59e1` | `qfxmythictalents-retail.json` |
| 群飞轩天赋推荐 | 新手盒子（无 CF 标签） | mod_id `24411` | `qfxmythictalents.json` |
| QFXToolBox | 网易DD / 新手盒子 | SN / mod_id `21596` | `qfxtoolbox-retail.json` / `qfxtoolbox.json` |

带 CurseForge 标签的新手盒子项目（例如 QFX Skill Alerts 21093、QFXfocus 23336、QFX SystemBar 21185）由 CF 自动同步，不跑本流程；它们在 `configs/_cf_sync_skip/` 里归档。
