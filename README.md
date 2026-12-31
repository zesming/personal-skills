# Personal Skills

个人维护的通用 agent skills，集中保存指令、参考资料、模板和辅助脚本。仓库暂为私有，不存放私钥、证书、凭据或上传回执。

## Skills

| Skill | 用途 |
| --- | --- |
| [devflow](skills/devflow/SKILL.md) | 按任务规模（完整、精简、批量修复）执行端到端开发流程：方向开放的方案阶段先经独立设计协作再收窄审查，开发与验收走独立对抗审查，交付带完整上下文包的 PR/MR 并完成回归与收尾。 |
| [agc-upload](skills/agc-upload/SKILL.md) | HarmonyOS 发布签名、打包、AGC API 上传与解析确认；不自动提审或分发。 |
| [app-icon-release](skills/app-icon-release/SKILL.md) | 配置、导出并校验 HarmonyOS、iOS 和 Android 图标与商店素材。 |
| [car-modeling](skills/car-modeling/SKILL.md) | 从照片或视频还原三维车辆，以同版实车参数和实拍校形，支持零件拆装、涂装和 GLB 网页展示。 |
| [project-audit](skills/project-audit/SKILL.md) | 从全局视角排查项目缺陷与过度实现/防御/测试，并跨产品、界面、代码、测试与 agent 指令寻找可精简或可机械化约束之处；也可按 PR/MR、提交区间或时间结合完整作者上下文做范围审查，区分阻断缺陷与可商量建议，经质证后交付报告或 PR/MR 审查结论。 |

每个 `skills/<name>/` 是一个完整单元，含 `references/`、`scripts/`、`assets/` 等配套文件，相对引用以 skill 目录为基准。

## 安装

仓库里的 `skills/<name>/` 是每个技能的源目录。按客户端使用以下两个入口，软链接都直接指向仓库。

### 入口目录

| 客户端 | 用户级 skills 入口 |
| --- | --- |
| Antigravity（Gemini 桌面端 / `agy` CLI）、Codex、DeepSeek Harness、TRAE CLI 等支持共享目录的客户端 | `~/.agents/skills/` |
| Claude Code | `~/.claude/skills/`，或 `$CLAUDE_CONFIG_DIR/skills/` |

Antigravity、Codex、DeepSeek Harness 和 TRAE CLI 等客户端均直接读取共享入口 `~/.agents/skills/`，避免在 `~/.gemini/config/skills/`、`~/.codex/skills/`、`~/.dsh/skills/` 和 `~/.trae/skills/` 再建同名链接。Claude Code 不从 `~/.agents/skills/` 加载技能，需要单独建立链接。

### 建立链接

```sh
REPO="$HOME/Projects/personal-skills"
CLAUDE_SKILLS="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"

for root in "$HOME/.agents/skills" "$CLAUDE_SKILLS"; do
  mkdir -p "$root" || continue
  for skill in "$REPO"/skills/*; do
    [ -r "$skill/SKILL.md" ] || continue
    target="$root/${skill##*/}"
    if [ -L "$target" ] && [ "$target" -ef "$skill" ]; then
      continue
    elif [ -e "$target" ] || [ -L "$target" ]; then
      printf '跳过已存在的入口 %s\n' "$target" >&2
    else
      ln -s "$skill" "$target"
    fi
  done
done
```

重复运行会复用正确的链接，并提示需要检查的同名入口。若按旧版说明安装过，确认共享入口可用后，可移除 Antigravity（`~/.gemini/config/skills/`）、Codex、DeepSeek Harness 和 TRAE CLI 专用目录里指向本仓库的旧链接。

### 验证

```sh
REPO="$HOME/Projects/personal-skills"
CLAUDE_SKILLS="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"

for root in "$HOME/.agents/skills" "$CLAUDE_SKILLS"; do
  for skill in "$REPO"/skills/*; do
    [ -r "$skill/SKILL.md" ] || continue
    target="$root/${skill##*/}"
    if [ ! -L "$target" ] || [ ! "$target" -ef "$skill" ]; then
      printf '缺失或指向错误 %s\n' "$target" >&2
    fi
  done
done
```

再在对应客户端的技能列表中确认条目可用；未识别时重载技能或重启客户端。

Antigravity 可在设置中的项目 Customizations 查看技能；建立链接后新开对话，仍未出现时重启应用。CLI 可运行 `/skills reload` 重新加载。

## 使用

从任一安装入口或仓库目录修改，改的都是同一份文件，无需复制。远端同步通过 Git 提交、推送与拉取。

安装入口是本机绝对路径软链接：移动或重新克隆仓库后需重建链接；切换仓库分支会改变本机使用的技能版本。
