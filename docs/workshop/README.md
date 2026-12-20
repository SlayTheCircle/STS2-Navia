# 角色 Mod 发行与工坊简介

每仓使用 scripts/release 下的 v1 工具。共享原件由组织 .github 仓库的 maintenance/v1 维护。填空依据是赛诺和法尔伽已发布的双语简介。

1. 打开 docs/workshop/profile.json，只填写中文引言 tagline_zh、中文玩法 gameplay_zh 和英文角色及玩法 character_and_gameplay_en。各填一段纯文本。中文角色名取自清单，双语开头、游戏名和标点由模板补齐。角色名、机制和内容数量须有项目资料支持。
2. 在 CHANGELOG.md 的当版段落写入玩家可见变化，增加标题 `### 工坊摘要 / Workshop summary`，下面按中文、英文各写一段单行纯文本。已迁移的历史发行使用 docs/workshop/updates 内的核准摘要。版本、分支、依赖和链接由清单与打包配置产生。
3. 完成长驻工具的环境配置后运行 `MOD_PACKAGE_CHANNEL=release bash scripts/package.sh`。运行 `python3 scripts/release/release.py vX.Y.Z`，或用 `--assets DIR` 指向该版本的三个已下载 ZIP 及校验文件。预览位于 local_dev/release-preview/vX.Y.Z，内含 GitHub 正文、工坊长期简介和 Change Notes。
4. 工坊长期简介遵循 scripts/release/description.bbcode。保留 BBCode、空行、标点、启用方法、订阅链接、署名及职责原文。历史物品从维护者核对的线上正文 baseline.bbcode 开始，常规更新原样沿用。若本次明确更新简介的版本段与需求，预览及提交均使用 `--refresh-description`，逐行核对差异。历史翻译、更新栏和署名例外按原文保留。新角色的特殊署名或语言扩展须先取得维护者确认。
5. 首发时在私有 local_dev/workshop 配好 config.sh 中的 REPO、VDF_TITLE、WORKSHOP_OWNER，并放入 cover.jpg。SteamCMD 与已有登录名取自本机 STEAMCMD、STEAM_ACCOUNT。发布前先预览；明确授权上传后用 `bash scripts/release/steam.sh submit vX.Y.Z`，首次创建另加 `--create`。脚本只取该 tag 的工坊 ZIP 和校验文件，使用已有登录会话。登录过期时由维护者在同一 SteamCMD 安装中交互续登。
6. 上传后用 `bash scripts/release/steam.sh verify vX.Y.Z` 核对线上正文、改动说明和重新下载的文件。若上传超时或物品尚在审核，保留 pending-submission.json，核对 Steam 的物品 ID 再验证。确认上传从未生效后，才将待核对记录移入私有报告并重新提交。核对报告记录 SteamCMD 实际下载位置，持久缓存须确认归属后清理。

仓库发布的草稿由同一个预览程序生成。游戏实测结论来自该角色的验收记录。SpireStage 的真实游戏测试、源码检查与 ZIP 哈希各有独立用途。

逐行差异见预览中的 description.diff。版本配置位于 scripts/release/targets.json，按 stable、beta 分别声明实际游戏版本和 RitsuLib compat。多仓同步时先验证新目标能够编译和加载，再更新对应构建输入与角色验收记录。
