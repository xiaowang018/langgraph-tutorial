// 04 记忆持久化 / 演示：FileSaver 的 save/load 检查点落盘，对比 MemorySaver 的行为差异
// 运行：node case/filesaver-demo.mjs
// 对应 source/packages/agent-core/src/FileSaver.ts：load(29-71)、save(74-114)、put/putWrites/deleteThread(116-131)；
//      TS 版与 source/.../FileSaver.js 逻辑等价，案例按 .ts 的行号注释
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const fail = (msg) => {
  console.error(`[FAIL] ${msg}`);
  process.exit(1);
};
const assert = (cond, msg) => {
  if (!cond) fail(msg);
};

// ── 源码里的两个转换函数（FileSaver.ts:5-15）：checkpoint 在内存里是 Uint8Array，落盘要转可读 JSON
function uint8ToPlainText(arr) {
  const text = new TextDecoder().decode(arr);
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}
function plainTextToUint8(data) {
  const text = typeof data === 'string' ? data : JSON.stringify(data);
  return new TextEncoder().encode(text);
}

// ── 最小 MemorySaver 复刻（源码用 @langchain/langgraph 的 MemorySaver，其内部结构是 storage/writes 两层字典）
class MemorySaver {
  constructor() {
    // storage[threadId][namespace][checkpointId] = [checkpointBytes, metadataBytes, parentCheckpointId]
    this.storage = {};
    // writes[threadId][taskKey] = [taskPath, channel, writeBytes]
    this.writes = {};
  }
  // 注意：源码里 checkpoint/metadata 进内存前已是 Uint8Array（langgraph 用 JsonPlusSerializer 序列化过），
  // 所以这里也必须存 Uint8Array，否则 FileSaver.save() 里的 TextDecoder 会报 ERR_INVALID_ARG_TYPE。
  async put(config, checkpoint, metadata) {
    const threadId = config.configurable.thread_id;
    const ns = config.configurable.checkpoint_ns ?? '';
    this.storage[threadId] ??= {};
    this.storage[threadId][ns] ??= {};
    this.storage[threadId][ns][checkpoint.id] = [
      plainTextToUint8(checkpoint),
      plainTextToUint8(metadata),
      config.configurable.checkpoint_id ?? null,
    ];
    return config;
  }
  async putWrites(config, writes, taskId) {
    const threadId = config.configurable.thread_id;
    this.writes[threadId] ??= {};
    this.writes[threadId][taskId] = [threadId, 'messages', plainTextToUint8(writes)];
  }
  async deleteThread(threadId) {
    delete this.storage[threadId];
    delete this.writes[threadId];
  }
}

// ── 复刻 FileSaver（FileSaver.ts:17-131）
class FileSaver extends MemorySaver {
  constructor(filePath) {
    super();
    this.filePath = filePath;
    this.load();
  }

  // FileSaver.ts:29-71 —— 从磁盘读回，转成 Uint8Array 塞进内存结构
  load() {
    if (!fs.existsSync(this.filePath)) return;
    try {
      const data = JSON.parse(fs.readFileSync(this.filePath, 'utf8'));
      if (data.storage) {
        for (const [threadId, nsRecord] of Object.entries(data.storage)) {
          this.storage[threadId] = {};
          for (const [ns, cpRecord] of Object.entries(nsRecord)) {
            this.storage[threadId][ns] = {};
            for (const [checkpointId, tuple] of Object.entries(cpRecord)) {
              this.storage[threadId][ns][checkpointId] = [
                plainTextToUint8(tuple[0]),
                plainTextToUint8(tuple[1]),
                tuple[2],
              ];
            }
          }
        }
      }
      if (data.writes) {
        for (const [outerKey, innerRecord] of Object.entries(data.writes)) {
          this.writes[outerKey] = {};
          for (const [innerKey, tuple] of Object.entries(innerRecord)) {
            this.writes[outerKey][innerKey] = [tuple[0], tuple[1], plainTextToUint8(tuple[2])];
          }
        }
      }
    } catch (error) {
      console.error('加载记忆失败', error.message);
    }
  }

  // FileSaver.ts:74-114 —— 把内存结构转成可读 JSON 落盘
  save() {
    const data = { storage: {}, writes: {} };
    for (const [threadId, nsRecord] of Object.entries(this.storage)) {
      data.storage[threadId] = {};
      for (const [ns, cpRecord] of Object.entries(nsRecord)) {
        data.storage[threadId][ns] = {};
        for (const [checkpointId, tuple] of Object.entries(cpRecord)) {
          data.storage[threadId][ns][checkpointId] = [
            uint8ToPlainText(tuple[0]),
            uint8ToPlainText(tuple[1]),
            tuple[2],
          ];
        }
      }
    }
    for (const [outerKey, innerRecord] of Object.entries(this.writes)) {
      data.writes[outerKey] = {};
      for (const [innerKey, tuple] of Object.entries(innerRecord)) {
        data.writes[outerKey][innerKey] = [tuple[0], tuple[1], uint8ToPlainText(tuple[2])];
      }
    }
    const dir = path.dirname(this.filePath);
    if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(this.filePath, JSON.stringify(data, null, 2), 'utf8');
  }

  // FileSaver.ts:122-131 —— 三个写操作都覆写回盘
  async put(config, checkpoint, metadata) {
    const result = await super.put(config, checkpoint, metadata);
    this.save();
    return result;
  }
  async putWrites(config, writes, taskId) {
    await super.putWrites(config, writes, taskId);
    this.save();
  }
  async deleteThread(threadId) {
    await super.deleteThread(threadId);
    this.save();
  }
}

// ══ 演示
const sandbox = fs.mkdtempSync(path.join(os.tmpdir(), 'imooc-claw-fs-'));
// 兜底清理：断言失败提前退出时也删掉临时目录，避免 %TEMP% 积残留
const __cleanup = () => { try { fs.rmSync(sandbox, { recursive: true, force: true }); } catch {} };
process.on('exit', __cleanup);
// 对应 index.ts:330-332：memory/<threadId>.json
const filePath = path.join(sandbox, '.imooc_claw', 'memory', 'demo-thread.json');
const threadId = 'demo-thread';

console.log('=== 1. MemorySaver：纯内存，进程结束即丢 ===');
const mem = new MemorySaver();
await mem.put(
  { configurable: { thread_id: threadId, checkpoint_ns: '' } },
  { id: 'cp-1', channel_values: { messages: [{ role: 'user', content: '你好' }] } },
  { step: 0, source: 'input' },
);
console.log('内存里的 thread 数 =', Object.keys(mem.storage).length);
console.log('磁盘上有没有文件 =', fs.existsSync(filePath));
assert(Object.keys(mem.storage).length === 1, 'MemorySaver 应持有 1 个 thread');
assert(!fs.existsSync(filePath), 'MemorySaver 不应产生任何磁盘文件');

console.log('\n=== 2. FileSaver：写入即落盘 ===');
const saver = new FileSaver(filePath);
await saver.put(
  { configurable: { thread_id: threadId, checkpoint_ns: '' } },
  { id: 'cp-1', channel_values: { messages: [{ role: 'user', content: '你好' }] } },
  { step: 0, source: 'input' },
);
console.log('文件已生成 =', fs.existsSync(filePath));
console.log('目录 =', path.relative(sandbox, path.dirname(filePath)).replace(/\\/g, '/'));
console.log('落盘内容（checkpoint 已从 Uint8Array 转成可读 JSON）:');
console.log(fs.readFileSync(filePath, 'utf8'));

assert(fs.existsSync(filePath), 'FileSaver.put 后必须落盘');
assert(filePath.includes(path.join('memory', 'demo-thread.json')), '路径应为 memory/<threadId>.json');

const disk = JSON.parse(fs.readFileSync(filePath, 'utf8'));
assert(disk.storage[threadId][''] !== undefined, 'storage 应按 threadId → namespace 分层');
const firstTuple = disk.storage[threadId]['']['cp-1'];
assert(typeof firstTuple[0] === 'object', 'checkpoint 应已还原成对象，而不是 Uint8Array');

console.log('\n=== 3. 补写一条 checkpoint 与 write ===');
await saver.put(
  { configurable: { thread_id: threadId, checkpoint_ns: '', checkpoint_id: 'cp-1' } },
  { id: 'cp-2', channel_values: { messages: [{ role: 'assistant', content: '你好，我是 ImoocClaw' }] } },
  { step: 1, source: 'loop' },
);
await saver.putWrites(
  { configurable: { thread_id: threadId } },
  { task1: { messages: 'write-bytes' } },
  'task-1',
);
const disk2 = JSON.parse(fs.readFileSync(filePath, 'utf8'));
console.log('checkpoint 数量 =', Object.keys(disk2.storage[threadId]['']).length);
console.log('writes 键 =', Object.keys(disk2.writes[threadId]));

assert(Object.keys(disk2.storage[threadId]['']).length === 2, '应有 cp-1、cp-2 两个 checkpoint');
assert(disk2.writes[threadId]['task-1'] !== undefined, 'writes 应记录 task-1');

console.log('\n=== 4. 换一个实例重新 load（模拟进程重启）===');
const revived = new FileSaver(filePath);
const restored = revived.storage[threadId]['']['cp-2'];
const restoredMsg = JSON.parse(new TextDecoder().decode(restored[0]));
console.log('读回的 checkpoint 内容 =', JSON.stringify(restoredMsg));
console.log('内存里是否已恢复为 Uint8Array =', restored[0] instanceof Uint8Array);

assert(restored[0] instanceof Uint8Array, 'load 后应还原为 Uint8Array');
assert(restoredMsg.channel_values.messages[0].content === '你好，我是 ImoocClaw', '读回内容应与写入一致');

console.log('\n=== 5. deleteThread ===');
await revived.deleteThread(threadId);
const disk3 = JSON.parse(fs.readFileSync(filePath, 'utf8'));
console.log('删除后 storage =', JSON.stringify(disk3.storage));
console.log('删除后 writes  =', JSON.stringify(disk3.writes));

assert(disk3.storage[threadId] === undefined, 'deleteThread 后该 thread 应从磁盘移除');
assert(disk3.writes[threadId] === undefined, 'deleteThread 应同时清掉 writes');

console.log('\n=== 6. 一句话总结差异 ===');
console.log('MemorySaver：只活在本进程内存里，重启丢失；适合单元测试与临时会话。');
console.log('FileSaver  ：继承 MemorySaver，每次 put/putWrites/deleteThread 后整体覆写一个 JSON 文件；重启可续跑。');

fs.rmSync(sandbox, { recursive: true, force: true });
console.log('\n[OK] filesaver-demo 全部断言通过（沙盒已清理）');
