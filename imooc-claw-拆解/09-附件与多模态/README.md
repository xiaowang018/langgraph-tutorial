# 第 09 章 附件与多模态

> 拆解对象：`source/apps/api/src/models/models.attachments.service.ts`（666 行）、`source/packages/agent-core/src/index.ts` 的 fileid 中间件、`source/apps/webui/src/pages/chatbot/index.tsx` 的附件区。本章路径带 `source/` 前缀。

## 1. 本章目标

- 一个附件从上传到进模型，中间经过哪几个落盘结构和几次形态转换：`token` → `meta` → `filePath` → 模型消息块。
- 图片走 OSS 公网 URL，文档走百炼 `fileid://`，两条路各自的前置条件是什么。
- 为什么"上传成功"不等于"能读"，以及缺密钥时会在哪一步 400。

## 2. 模块在系统中的位置

```
前端 chatbot/index.tsx（附件选择、上传、预览）
   │ POST /models-streaming/attachments（multipart，最多 10 个，单文件 ≤15 MB）
   ▼
ModelsAttachmentsService.saveUploadedFiles
   ├─ ~/.imooc_claw/attachments/files/<token><ext>
   └─ ~/.imooc_claw/attachments/meta/<token>.json
   │  返回 ChatAttachmentDto[]（token/name/mimeType/size/kind/url）

发消息时 POST /models-streaming { input, attachments:[{token}] }
   ▼
streamChat
   ├─ resolveAttachments(tokens) → 校验 meta 与文件都在
   ├─ resolveBailianFileReferences(attachments, modelConfig)   ← 非图片要 fileId
   ├─ createAgent(..., runtimeContext.bailianFileReferences)   ← 中间件注入 fileid://
   └─ buildModelMessages(input, attachments, modelConfig, [fileidSystemContent])
        ├─ 有图片 → [{type:'image_url'}, {type:'text'}]
        └─ 只有文档 → 纯文本，引用靠 system 里的 fileid://
```

## 3. 源码位置

| 文件 | 字节 | 行数 | 本章用到的部分 |
|:--|--:|--:|:--|
| `apps/api/src/models/models.attachments.service.ts` | 20807 | 666 | 全部；核心是 `saveUploadedFiles`（65-99）、`buildModelMessages`（101-168）、`resolveBailianFileReferences`（170-246）、`buildImageBlocks`（346-366）、`putObjectToOss`（428-478） |
| `packages/agent-core/src/index.ts` | 11630 | 371 | `buildFileReferenceSystemContent`（228-238）、`createBailianFileReferenceMiddleware`（240-275） |
| `apps/api/src/models/models.langchain.controller.ts` | 19860 | 660 | 上传路由（84-102）、下载路由（117-143）、流式里调用附件服务（194-271） |
| `apps/webui/src/pages/chatbot/service.ts` | 7773 | 324 | `uploadChatAttachments`（228-242） |
| `apps/webui/src/pages/chatbot/index.tsx` | 55112 | 1772 | 附件区与上传状态（1123-1142） |

## 4. 关键流程

### 4.1 上传：一次写两个文件

| 步 | 代码位置 | 产物 |
|:--|:--|:--|
| 1 | `:66-68` | 空数组直接 400 `未检测到可上传的附件` |
| 2 | `:72` | `token = randomUUID()`，后续一切以它为主键 |
| 3 | `:74,605-608` | 文件名归一化：只留 `\w.-()`、中文、空格，`path.basename` 去掉目录 |
| 4 | `:75-77,648-665` | MIME：优先客户端给的，其次按扩展名映射，兜底 `application/octet-stream` |
| 5 | `:78-79` | 本地可访问 URL：`${API_PUBLIC_BASE_URL}/models-streaming/attachments/<token>/download` |
| 6 | `:84,626-646` | 判定 `kind`：image / document / spreadsheet / text / binary |
| 7 | `:90-95` | 写 `files/<token><ext>` 与 `meta/<token>.json` |

`kind` 的判定顺序：图片（`image/*` 或 `.png/.jpg/.jpeg/.gif/.webp`）→ 文档（`.doc/.docx/.pdf`）→ 表格（`.xlsx/.xls/.csv`）→ 文本（`text/*` 或 `.txt/.md/.json/.yaml/.yml/.xml/.html`）→ 其余 binary。注意 `.csv` 同时满足"表格"和"text/*"，因为先判表格，最终是 `spreadsheet`。

### 4.2 图片：必须过 OSS

| 步 | 代码位置 | 条件 / 结果 |
|:--|:--|:--|
| 1 | `:350-352` | 每张图 `ensureImageOssUrl` |
| 2 | `:369-374` | meta 里已有 `ossUrl` 直接复用 |
| 3 | `:376-380` | 读 `ALIBABA_CLOUD_ACCESS_KEY_ID` / `ALIBABA_CLOUD_ACCESS_KEY_SECRET`，缺任一 → 400 `缺少 OSS 访问凭证，无法上传图片附件` |
| 4 | `:428-478` | HMAC-SHA1 签名后 `PUT https://imooc-claw.oss-cn-hangzhou.aliyuncs.com/<objectKey>`，头里 `x-oss-object-acl: public-read` |
| 5 | `:409-425` | 把 `ossObjectKey`/`ossUrl` 回写 meta（下次复用） |
| 6 | `:354-365` | 组装成 `[{type:'image_url', image_url:{url}}, {type:'text', text: input}]` |

对象键格式：`chatbot/attachments/<yyyy>/<mm>/<dd>/<token>-<name>`（`:610-624`）。bucket、endpoint 是常量（`:54-56`）。

### 4.3 文档：必须走百炼 fileId

| 步 | 代码位置 | 条件 / 结果 |
|:--|:--|:--|
| 1 | `:198-215` | 没有非图片附件时，直接返回带 `url` 的引用，不调百炼 |
| 2 | `:480-493` | `supportsBailianFileId`：`base_url` 必须含 `dashscope.aliyuncs.com` 或 `.maas.aliyuncs.com`；`provider` 为空或属于 `qwen/openai/aliyun/dashscope/baichuan/deepseek/zhipu` |
| 3 | `:219-223` | 不支持 → 400 `当前模型不支持文档附件直读，请将 Agent 绑定到 qwen-long 或 qwen-doc-turbo 后重试。` |
| 4 | `:295-344` | `POST {base_url}/files`，multipart：`file`（Blob）+ `purpose=file-extract`；鉴权 `Bearer <api_key>` |
| 5 | `:516-569` | 轮询 `GET {base_url}/files/<id>`，最多 10 次、每次间隔 800 ms；`status` 为空或 `processed` 视为就绪，`error/failed` 抛 400，10 次仍未就绪只告警继续 |
| 6 | `:234-245` | 返回 `{token,name,kind,url,fileId}[]` |

`api_key` 解析（`:495-505`）与第 03 章一致：`use_env_api_key===1` 时按变量名取环境变量。

### 4.4 fileid 怎么进入模型

两处都用同一份 `fileId` 列表，一处走 system 消息、一处走工具上下文：

| 位置 | 代码 | 形态 |
|:--|:--|:--|
| system 块 | `models.langchain.controller.ts:259-271` → `buildModelMessages(..., [fileidSystemContent])` | `{role:'system', content:'fileid://a,fileid://b'}` |
| 中间件 | `index.ts:228-238` | 同上字符串；`wrapModelCall` 里 `systemMessage.concat(new SystemMessage(...))` |
| 模型消息 | `:157-167` | `[{role:'system'}, {role:'user', content: input 或默认提示}]` |

图片不拼 fileid（`:231-233` 显式过滤 `kind !== 'image'`），只走 `image_url` 块。

### 4.5 数据形态变化

```
File（浏览器）→ multipart → UploadedFileLike { originalname, mimetype, size, buffer }
  → StoredAttachment（token, safeName, mimeType, size, kind, createdAt, storedName, url）
  → 磁盘 files/<token><ext> + meta/<token>.json
  → ChatAttachmentDto（对外，去掉 storedName/createdAt）
  → 请求里只回传 { token }
  → resolveAttachment → ResolvedAttachment（+filePath）
  → 图片：ossUrl → image_url 块；文档：fileId → fileid:// → system 块
```

## 5. 案例代码

| 文件 | 演示什么 |
|:--|:--|
| `case/attachment-flow.mjs` | 五段演示：mock 上传四个文件（PDF/PNG/CSV/BIN，看 `kind` 判定）、`meta.json` 记账、前端只回传 token 的解析（含未知 token）、文档走百炼 `fileid://` 而图片不拼 fileid、`[DRY_RUN]` 打印将要发送的 `/files` 请求结构；跑完清理沙盒 |

```bash
node case/attachment-flow.mjs
```

真实 stdout（本机 Node v24.11.1，退出码 0；全文照贴）：

```text
=== 0. 运行模式 ===
IMOOC_DRY_RUN = (未设置)
LLM_API_KEY   = (未设置)
模式          = DRY_RUN

=== 1. 上传（mock，不联网）===
report.pdf     kind=document     size=10240  token=34451394…  url=/models-streaming/attachments/34451394-711e-4f0b-af4b-3c009a7add0f/download
chart.png      kind=image        size= 2048  token=5d1fc50f…  url=/models-streaming/attachments/5d1fc50f-7b93-4258-83c0-7e5280b74918/download
data.csv       kind=spreadsheet  size=  512  token=59ee6945…  url=/models-streaming/attachments/59ee6945-e0e0-4c54-8097-c419d9ebb584/download
unknown.bin    kind=binary       size=   16  token=db4187ba…  url=/models-streaming/attachments/db4187ba-bbda-4b18-8f0d-5040a368de13/download

=== 2. token 记账：meta.json 落盘 ===
report.pdf     meta.json 存在=true  name=report.pdf
chart.png      meta.json 存在=true  name=chart.png
data.csv       meta.json 存在=true  name=data.csv
unknown.bin    meta.json 存在=true  name=unknown.bin

=== 3. 前端回传 token 解析 ===
回传 = ["34451394…","59ee6945…","no-such-…","(空)","  …"]
命中 = [ 'report.pdf', 'data.csv' ]
resolveAttachment(未知) → 附件不存在: no-such-token

=== 4. fileid 引用链路 ===
report.pdf     kind=document     via=bailian-fileid     fileId=<DRY_RUN:file_id_of_report.pdf>
data.csv       kind=spreadsheet  via=bailian-fileid     fileId=<DRY_RUN:file_id_of_data.csv>

注入到 system 的 fileid 串 = fileid://<DRY_RUN:file_id_of_report.pdf>,fileid://<DRY_RUN:file_id_of_data.csv>
只有图片时的 system content = undefined (undefined → middleware 跳过创建)

=== 5. DRY_RUN 与 LIVE 分支 ===
[DRY_RUN] 未发起任何外网请求。将要发送的请求结构：
{
  "endpoint": "https://dashscope.aliyuncs.com/compatible-mode/v1/files",
  "method": "POST",
  "headers": {
    "Authorization": "Bearer <env:DASHSCOPE_API_KEY>"
  },
  "body": {
    "purpose": "file-extract",
    "files": [
      "report.pdf",
      "data.csv"
    ]
  }
}
[DRY_RUN] 本地回环收到: [{"method":"POST","url":"/files"}]
[DRY_RUN] 回环响应: {"id":"file-mock-001","status":"processed"}

清理后 sandbox 是否存在 = false

[OK] attachment-flow 全部断言通过（沙盒已清理）
```

第 1 段把 4.1 节的 `kind` 判定顺序跑了一遍：`.csv` 落到 `spreadsheet` 而不是 `text`，`.bin` 落到 `binary`。第 4 段印证 4.4 节：只有非图片附件拼 `fileid://`，而"只有图片"时 system content 是 `undefined`、中间件根本不创建。

注意：`token` 是 `randomUUID()`（4.2 节），每次运行都会变。上面贴的是本次运行的值；同一次输出里除这几行随机值外，其余行逐字一致。

## 6. 逐段讲解

> 表格里不带文件名的行号（如 `:101-168`）默认指 `apps/api/src/models/models.attachments.service.ts`；行内写了文件名的（如 `index.ts:240-275`）以行内为准。

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `:54-56` | OSS bucket / endpoint / host 三个常量 | 单环境硬编码，换 bucket 要改代码 |
| `:61-63` | `attachments/` 下分 `files/` 与 `meta/` | 内容与元数据分离，删一个 token 要删两处 |
| `:72-98` | 一次上传循环处理多文件 | `FilesInterceptor('files', 10)` 最多 10 个，逐个发 token |
| `:77` | `storedName = token + ext` | 用 token 做文件名，隔离同名文件、避免路径注入 |
| `:90-95` | 先写内容再写 meta | 反过来的话会出现"meta 有、文件没有"的坏引用 |
| `:101-168` | `buildModelMessages`：分块、校验、拼接 | 图片与文档的协议不同，必须在这里分叉 |
| `:109-111` | 无附件无额外 system 块时走快路径 | 纯文本对话不付额外开销 |
| `:127-133` | 有非图片附件但模型不支持 → 400 | 早失败，别让模型收到读不懂的引用 |
| `:135-145` | system 块放最前 | 百炼要求 `fileid://` 在 system 里 |
| `:157-167` | 无输入但有文档时补默认提示 | 让"只传文件不说话"也能触发分析 |
| `:170-246` | `resolveBailianFileReferences` | 只有非图片附件才上传百炼；图片保留 `url` |
| `:277-293` | `resolveAttachment`：meta 与文件都要在 | 任一缺失给 404，区分"没传过"和"文件丢了" |
| `:315-321` | `fetch(baseUrl + '/files')`，`Authorization` 只打印前 8 位 + `***` | 日志里避免整段密钥 |
| `:428-478` | OSS 签名：`PUT\n\n<mime>\n<date>\n<x-oss-object-acl>\n/bucket/key` | 阿里云 OSS V1 签名的固定拼接顺序，顺序错就是 403 |
| `:452-455` | `Buffer` 转 `ArrayBuffer` 再包 `Blob` | `fetch` 的 body 只接受标准 BodyInit |
| `:516-569` | 轮询解析状态 | 文档解析是异步的，不等到 `processed` 直接引用会读不到内容 |
| `:600-603` | 本地下载 URL 依赖 `API_PUBLIC_BASE_URL` | 没配时是相对路径（以 `/` 开头），前端拿到的 URL 不可直接访问 |
| `index.ts:240-275` | 无 fileId 时返回 `null`，有则建中间件 | 避免每轮对话都注入一个空的 system 消息 |

## 7. 踩坑与注意

### 7.1 图片附件没有 OSS 凭证就直接失败

- 现象：`:376-380` 缺 `ALIBABA_CLOUD_ACCESS_KEY_ID`/`ALIBABA_CLOUD_ACCESS_KEY_SECRET` 抛 400。
- 后果：本机不配 OSS 时，**任何图片**都发不出去，错误信息出现在流式响应的 `error` 帧里（HTTP 仍是 200）。
- 规避：只测文档/文本附件，或配齐环境变量。本章案例走 `[DRY_RUN]`，不真传。

### 7.2 文档直读要求 base_url 命中百炼域名

- 现象：`supportsBailianFileId` 先看 `base_url` 是否含 `dashscope.aliyuncs.com` / `.maas.aliyuncs.com`，再看 provider。
- 后果：用别家的 OpenAI 兼容网关时，上传 PDF 必 400，即使模型本身支持文档。
- 规避：文档类附件只能配 qwen-long / qwen-doc-turbo 这类百炼模型；否则改用文本附件让工作区工具去读。

### 7.3 `token` 没有格式校验，存在路径穿越

- 现象：`getMetaPath(token)`（`:576-578`）是 `path.join(metaDir, `${token}.json`)`，`token` 直接来自请求体（`resolveAttachments`，`:248-260`），没有类似 `chat-history` 的 `basename` 校验。
- 后果：构造 `token = "../../xxx"` 的请求可以让服务端去读 `~/.imooc_claw/` 之外的 JSON；内容必须是合法 `StoredAttachment` 才会继续，但"文件是否存在"本身已经泄露。
- 规避：接口只在本地/受信网络暴露；修法是给 token 加 UUID 正则校验（`models.chat-history.service.ts:506-514` 的 `normalizeThreadId` 是现成范本）。

### 7.4 图片被设为 `public-read`

- 现象：`:441,466` 显式 `x-oss-object-acl: public-read`，对象 URL 是永久公网地址。
- 后果：任何拿到 URL 的人都能看这张图；`ossUrl` 还会被写进 meta 与 `chat_history`。
- 规避：不要把含敏感信息的图片传到这套环境；生产应改为私有读 + 临时签名 URL。

### 7.5 轮询失败不阻断、10 次未就绪也继续

- 现象：`:530-536` 非 2xx 时"当作 ready"直接返回；`:565-568` 超时只告警。
- 后果：模型侧可能收到还没解析完的 `fileid`，表现为"读不到附件内容"或空回答。
- 规避：大文件先等一会儿再发；或把轮询次数/间隔调大（属于参数调整）。

### 7.6 `API_PUBLIC_BASE_URL` 未配置时下载链接不可用

- 现象：`:601` 缺省空串，`url` 变成 `/models-streaming/attachments/<token>/download`。
- 后果：前端在别的域名下打开时，相对路径会打到前端端口 8000 而不是 API 3000。
- 规避：显式配置 `API_PUBLIC_BASE_URL=http://localhost:3000`。

## 8. 本章验收

- [ ] 能说出上传会产生哪两个文件、文件名规则是什么。
- [ ] 能列出 `kind` 的判定顺序，并解释 `.csv` 为什么是 `spreadsheet`。
- [ ] 能说出图片与文档各自的前置条件（OSS 凭证 / 百炼域名），以及缺失时的报错。
- [ ] 能画出 `fileid://` 从上传到 system 消息的完整链路。
- [ ] `node case/attachment-flow.mjs` 退出码 0，无密钥时全程 `[DRY_RUN]`。
