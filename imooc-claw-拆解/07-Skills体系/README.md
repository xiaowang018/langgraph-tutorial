# 第 07 章 Skills 体系

> 拆解对象：`source/apps/api/src/skills/skills.service.ts`（734 行）、`source/apps/webui/src/pages/agents-config/skills/index.tsx`（214 行）、`source/packages/agent-core/src/readConfig.ts` 的 `readSelectedSkillContents`。本章路径带 `source/` 前缀。

## 1. 本章目标

- 一个 Skill 在磁盘上是什么：`~/.imooc_claw/skills/<name>/SKILL.md`，YAML frontmatter 里放元数据，正文是给模型看的指令。
- 安装命令 `npx skills add ...` 怎么被解析成"来源 + 技能名"，装完之后怎么被扫描、复制、登记到配置。
- 会话里勾选 Skill 后，正文是怎么被塞进 system prompt 的——以及为什么这会带来 token 膨胀。

## 2. 模块在系统中的位置

```
前端 skills/index.tsx
   │ POST /skills/install {command}      ← 安装（唯一会跑外部进程的接口）
   │ PUT  /skills/:name {active,...}     ← 启停
   │ DELETE /skills/:name                ← 删目录 + 删配置
   ▼
SkillsService
   ├─ parseInstallCommand → execFile('npx', [...])  → 临时目录
   ├─ findSkillFiles 递归找 SKILL.md
   ├─ parseSkillDocument（frontmatter + 正文）
   ├─ copyInstalledSkill → ~/.imooc_claw/skills/<name>/
   └─ writeRootConfig → skills.<name>
   
运行时（另一条路，不经 HTTP）：
createAgent → buildSystemPrompt → readSelectedSkillContents(skillNames)
   └─ 读 ~/.imooc_claw/skills/<name>/SKILL.md 正文 → 拼进 systemPrompt
```

## 3. 源码位置

| 文件 | 字节 | 行数 | 本章用到的部分 |
|:--|--:|--:|:--|
| `apps/api/src/skills/skills.service.ts` | 21762 | 734 | 安装（86-170）、命令解析（237-334）、扫描与解析（379-503）、复制（505-539）、DTO（621-669） |
| `apps/api/src/skills/skills.types.ts` | 210 | 12 | `SkillDto`（6 字段）+ `InstallSkillDto` |
| `apps/api/src/skills/skills.controller.ts` | 991 | 34 | 五个路由，含 `POST install` |
| `apps/webui/src/pages/agents-config/skills/index.tsx` | 6907 | 214 | 安装命令输入框、启停开关（乐观更新）、删除确认 |
| `packages/agent-core/src/readConfig.ts` | 2981 | 114 | `readSelectedSkillContents`（78-114）、`extractSkillContent`（49-56）、`isSkillEnabled`（58-76） |
| `packages/agent-core/src/index.ts` | 11630 | 371 | `buildSystemPrompt`（204-221）拼接 `## Skill: <name>` |

## 4. 关键流程

### 4.1 SKILL.md 的格式与解析结果

```markdown
---
name: frontend-design
description: 用于前端界面设计与实现规范
---

# 前端设计

正文指令……
```

| 解析产物 | 来源 | 缺省行为 |
|:--|:--|:--|
| `name` | frontmatter `name` | 目录名（`basename(dirname(skillFile))`） |
| `description` | frontmatter `description` | 正文第一条非空、非 `#` 开头的行（`extractBodySummary`） |
| `content` | 去掉 frontmatter 后的正文 | 没有 frontmatter 时就是全文 trim |

frontmatter 的取值规则（`skills.service.ts:463-494`）：按行匹配 `^([A-Za-z0-9_-]+)\s*:\s*(.*)$`，值两端的引号会被剥掉；值写成 `>` 或 `|` 时，取后续缩进行，`>` 合并成一行、`|` 保留换行。嵌套 YAML、数组、多级缩进都**不支持**。

### 4.2 安装的六个阶段

| 阶段 | 代码位置 | 输入 → 输出 |
|:--|:--|:--|
| 1 校验 | `:237-258` | body → `{command}`，缺了就 400 `请提供从 skills.sh 复制的安装命令。` |
| 2 分词 | `:260-334` | 命令串 → `tokens[]`（支持单双引号包裹） |
| 3 解析 | `:260-321` | tokens → `{source, skillNames[]}` |
| 4 执行 | `:336-377` | `execFile('npx', ['-y','skills','add',source, ...--skill,name, '--copy','--yes','--agent','claude-code'])`，cwd 是 `mkdtemp` 出来的临时目录，`CI=1` |
| 5 扫描 | `:379-422` | 临时目录 → 所有 `SKILL.md` 路径（跳过 `node_modules`） |
| 6 登记 | `:120-159` | 逐个复制到 `~/.imooc_claw/skills/<name>`，写入 `skills` 段，返回本次涉及的 DTO |

命令解析的细节（决定了"哪些命令会被拒"）：

| 输入片段 | 处理 | 代码 |
|:--|:--|:--|
| 前三个 token 不是 `npx skills add` | 400 `当前仅支持 skills.sh 的 \`npx skills add ...\` 安装命令。` | `:263-268` |
| `--skill x` / `-s x` | 追加到 `skillNames`，并跳过值 | `:276-287` |
| `--list` / `-l` | 400 `列表命令不能用于安装…` | `:289-294` |
| `--agent x` / `-a x` / `--from x` | 跳过值 | `:296-303` |
| 其他 `-` 开头 | 跳过（`--copy`、`--yes` 这类开关） | `:296-303` |
| 第一个非选项 token | 记为 `source`（后续非选项 token 被忽略） | `:305-307` |
| 解析不到 `source` | 400 `未从安装命令中解析到 Skill 来源地址。` | `:310-315` |

### 4.3 覆盖式登记规则

| 情况 | 结果 | 代码 |
|:--|:--|:--|
| 新 Skill | 写 `{description, active:1, source, installCommand, installedAt}` | `:130-136` |
| 已存在的 Skill | 保留原 `active`，其余字段刷新 | `:131-136` |
| 安装后一个 `SKILL.md` 都没找到 | 400 `未从安装命令中发现任何可用的 SKILL.md 文件。`，不写配置 | `:107-113` |
| 临时目录 | 无论成败都 `rm -rf` | `:166-169` |

### 4.4 运行时如何注入 systemPrompt

`buildSystemPrompt`（`index.ts:204-221`）的拼接顺序是固定的：

```
<agentConfig.systemPrompt>
<沙箱护栏：虚拟文件系统说明 + 禁止宿主机绝对路径>
以下是用户本次对话显式启用的 Skills，请在回答时严格遵循其中相关流程与约束：
## Skill: <name1>
<正文1>

## Skill: <name2>
<正文2>
```

只有同时满足三个条件才会被注入（`readConfig.ts:93-109`）：名字在本次请求的 `skillNames` 里、配置 `skills[name]` 存在且启用、`~/.imooc_claw/skills/<name>/SKILL.md` 文件存在。任一不满足就静默跳过。

### 4.5 数据形态变化

```
安装命令字符串
  → tokens[] → {source, skillNames[]}
  → npx 下载到临时目录的 SKILL.md 集合
  → [{name, description, content}]
  → 复制到 ~/.imooc_claw/skills/<name>/（整目录）
  → 配置 skills.<name> = {description, active, source, installCommand, installedAt}
  → GET /skills 返回 SkillDto[]（每次都会去读一次 SKILL.md 补 description）

会话请求 {skillNames:['a','b']}
  → readSelectedSkillContents → [{name, content}]
  → systemPrompt 字符串（几份 SKILL.md 全文拼进去）
  → createDeepAgent({ systemPrompt })
```

## 5. 案例代码

| 文件 | 演示什么 |
|:--|:--|
| `case/skill-md-parse.mjs` | 九段演示：标准 frontmatter、无 frontmatter、字段为空、`>`/`|` 块标量、引号与大小写键、`isSkillEnabled` 六种取值、注册表与磁盘目录对齐、注入 systemPrompt（含空选择）、多 Skill 合并 |

```bash
node case/skill-md-parse.mjs
```

真实 stdout（本机 Node v24.11.1，退出码 0；全文照贴）：

```text
=== 1. 标准 SKILL.md（带完整 frontmatter）===
name        = code-reviewer
description = 按团队规范审查 TypeScript 代码
content 前 40 字符 = "# 代码审查\n\n先看命名，再看类型，最后看错误处理。"

=== 2. 边界：没有 frontmatter ===
name        = plain-skill (兜底：目录名)
description = 没有任何 frontmatter。 (兜底：正文第一行非标题行)

=== 3. 边界：字段为空 ===
name        = empty-name (空字符串 → 落回目录名)
description = 真实描述在正文里。 (空白 → 落回正文摘要)

=== 4. 块标量（> 折行 / | 保留换行）===
> 折行结果 = "第一行 第二行"
| 保留结果 = "第一行\n第二行"

=== 5. 引号与大小写键 ===
name        = 带引号的名字
description = single-quoted

=== 6. 启停规则 isSkillEnabled ===
{"active":1}           → true
{"active":0}           → false
{"active":true}        → true
{"active":false}       → false
{"enabled":false}      → false
{}                     → true
undefined              → false

=== 7. 注册表：把配置里的 skills 与磁盘目录对齐 ===
请求 = [ 'code-reviewer', 'plain-skill', 'ghost' ]
生效 = [ 'code-reviewer' ]

=== 8. 注入 systemPrompt ===
你是一个代码助手。

你运行在一个虚拟沙箱文件系统中。

以下是用户本次对话显式启用的 Skills，请在回答时严格遵循其中相关流程与约束：

## Skill: code-reviewer
# 代码审查

先看命名，再看类型，最后看错误处理。

--- 空选择时 ---
你是一个代码助手。

你运行在一个虚拟沙箱文件系统中。

=== 9. 多 skill 合并 ===
你是一个代码助手。

你运行在一个虚拟沙箱文件系统中。

以下是用户本次对话显式启用的 Skills，请在回答时严格遵循其中相关流程与约束：

## Skill: code-reviewer
# 代码审查

先看命名，再看类型，最后看错误处理。

## Skill: tester
先写失败用例。

合并后 Skill 段数 = 2

[OK] skill-md-parse 全部断言通过（沙盒已清理）
```

第 7 段最能说明问题：请求了 3 个 Skill，只有 `code-reviewer` 生效——`plain-skill` 没在配置里注册、`ghost` 在磁盘上没有目录，这正是 4.4 节三个必要条件里被静默跳过的两种。

## 6. 逐段讲解

> 表格里不带文件名的行号（如 `:52`）默认指 `apps/api/src/skills/skills.service.ts`；行内写了文件名的（如 `readConfig.ts:78-114`、`index.ts:204-221`）以行内为准。

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `:52` | `skillsDir = join(homedir(), '.imooc_claw', 'skills')` | Skill 是"用户级"资产，不放仓库里；与配置文件同根 |
| `:56-64` | `findAll`：配置里的每一项 → DTO，按名字排序 | 排序让前端列表稳定，不受 JSON 键顺序影响 |
| `:86-170` | `install` 全流程包在 try/catch/finally 里 | 任何失败都要清理临时目录；错误原样抛给 controller |
| `:89` | `mkdtemp(join(tmpdir(), 'imooc-claw-skills-'))` | 每次安装一个独立目录，避免并发安装互相污染 |
| `:120-137` | 逐个 `copyInstalledSkill` + 更新内存中的 `nextSkills` | 先把所有 Skill 复制成功再写配置（配置在循环之后写，`:143-146`） |
| `:172-209` | `update`：把现有 DTO 与 payload 合并后整体校验 | 前端只传 `{active}` 也能保存；`name` 被强制回当前名（`:190`），不允许改名 |
| `:211-235` | `remove`：先 `rm` 目录，再写配置 | 目录是内容、配置是索引，先删内容避免"索引没了但文件还在" |
| `:323-334` | `tokenizeCommand`：正则 `"..."|'...'|\S+` 分词后剥引号 | 不引 shell 解析器，避免注入；代价是不支持转义引号 |
| `:336-377` | `execFile` 而不是 `exec` | 参数是数组，天然免 shell 注入；`env` 里加 `CI=1` 让 npx 不交互 |
| `:360-376` | 失败时优先取 `stderr` 文本作为 400 的 message | 让前端看到 npx 的真实报错（如找不到包） |
| `:404-422` | 递归找 `SKILL.md`，显式跳过 `node_modules` | 安装产物里常带 `node_modules`，扫进去会误注册 |
| `:445-452` | `extractFrontmatter`：只认文件开头是 `---` 的情况 | frontmatter 必须在文件第一行，前面有空行就不算 |
| `:454-461` | `extractSkillContent`：`split(/^---\s*$/m)` 后取第 3 段起 | 与 frontmatter 互斥；没有 frontmatter 时返回全文 |
| `:496-503` | `extractBodySummary`：第一条非空非 `#` 行 | 没有 description 时的兜底，保证前端不显示空白 |
| `:505-512` | `copyInstalledSkill`：`rm` 目标目录后 `cp -r` | 覆盖式安装，避免旧文件残留 |
| `:621-650` | `toSkillDto` 每次都 `readFileSync(SKILL.md)` | 保证描述与磁盘一致；代价是列表接口 N 次文件读（见 7.4） |
| `:652-659` | `readInstalledSkillDocument` 用 try/catch 吞掉所有异常 | 目录被手动删了也不让列表 500，退化成空描述 |
| `readConfig.ts:78-114` | 运行时注入：读配置 → 过滤启用 → 读文件 → 抽正文 | 与安装侧复用同一套"剥 frontmatter"规则，但代码是复制的一份（不是同一函数） |
| `readConfig.ts:58-76` | `isSkillEnabled`：`active` 优先，其次 `enabled`，都缺省视为启用 | 兼容前端布尔字段 `enabled` 与后端 `0/1` |
| `index.ts:204-221` | 把 Skill 正文拼进 systemPrompt | 让模型的"行为约束"随会话走，而不是写死在代码里 |
| `skills/index.tsx:52-70` | 安装按钮：`installSkillByCommand` 后直接用返回的列表刷新 | 后端返回本次安装的 Skill，省一次 GET |
| `skills/index.tsx:72-95` | 启停：先本地改（乐观），失败回滚 | 开关点击要"秒响应"，网络失败再退回 |

## 7. 踩坑与注意

### 7.1 安装是唯一会执行外部进程的接口

- 现象：`:353` `execFile('npx', args, { cwd, env })`，且**没有 timeout**。
- 后果：网络慢时请求会一直挂着（前端按钮一直 loading）；`npx` 首次运行要下载 `skills` 包，耗时不可控；离线环境直接 400，message 是 npx 的 stderr。
- 规避：安装前确认 `npx` 可用与能访问 npm；对超时要容忍（浏览器/网关先断）。本拆解案例不执行真实安装，只演示解析。

### 7.2 勾选了 Skill 但没装文件 → 静默不注入

- 现象：`readConfig.ts:99-101` 文件不存在就 `return null`，随后被过滤掉。
- 后果：前端显示"已启用"，模型行为却没变化，排查时容易误以为"Skill 没生效"。
- 规避：检查 `~/.imooc_claw/skills/<name>/SKILL.md` 是否存在；`active=0` 与"文件缺失"的现象完全一样。

### 7.3 一份 SKILL.md 全文进 system prompt，token 会明显膨胀

- 现象：`index.ts:211-220` 把每份正文原样拼接，没有截断、没有摘要。
- 后果：勾 3 个长 Skill 就可能吃掉几万 token；每次 `createAgent` 都重新拼、重新计费。
- 规避：只勾当前任务需要的 Skill；SKILL.md 正文写短、把长资料放附件或工作区文件。

### 7.4 列表接口的 N 次文件读

- 现象：`toSkillDto`（`:621-650`）对每个 Skill 都 `readFileSync` 一次 SKILL.md。
- 后果：Skill 数量多时列表变慢；文件在网络盘上更明显。
- 规避：本仓库规模下可忽略；优化应加缓存并只在安装/删除时失效。

### 7.5 `name` 不允许通过 update 修改

- 现象：`:190` 强制 `name: normalizedName`，payload 里的 `name` 被覆盖。
- 后果：想"改名"只能删了重装（重装会重新下载）。
- 规避：把 Skill 名当成不可变主键；改名需求不要提给这个接口。

### 7.6 frontmatter 解析器很"窄"

- 现象：只支持单层 `key: value` 和 `>`/`|` 块；`description: [a, b]` 会被当成字面量字符串，`metadata:\n  x: y` 的缩进子键被忽略。
- 后果：从网上抄来的复杂 frontmatter 会解析出奇怪的值（例如把数组文本当描述）。
- 规避：SKILL.md 的 frontmatter 只写 `name` 和 `description` 两个简单字段；复杂元数据放正文。

## 8. 本章验收

- [ ] 能说出一个 Skill 的磁盘位置与 `SKILL.md` 的两段结构（frontmatter / 正文）。
- [ ] 能按顺序说出安装的六个阶段，并指出哪一步会执行外部进程。
- [ ] 能解释"勾选了但没注入"的三个必要条件。
- [ ] 能说出 Skill 正文最终拼到 system prompt 的哪个位置、为什么会 token 膨胀。
- [ ] `node case/skill-md-parse.mjs` 退出码 0，四种 SKILL.md 输入都得到正确的 `{name, description}`（含两种块标量）。
