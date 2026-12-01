# bohrium-skills

玻尔 × 北化联合赛（BUCT P1）阅读类赛题「红蓝对抗」胜出版 Skill 公开作品集。

本仓库收录 5 道设「GitHub 公开作品链接」附加分的阅读题胜出版，每个子目录即一题作品的完整 Skill（`SKILL.md` + 纯 Python 3 标准库脚本）。

## 作品清单

| 目录 | 题名 | 说明 |
|---|---|---|
| [product-arena-08-3027d350](product-arena-08-3027d350/) | 阅读01｜文献文档解析 | 多栏阅读顺序 / 表格检测 / 页眉页脚剔除 / 往返覆盖率校验 |
| [product-arena-01-5a9928c1](product-arena-01-5a9928c1/) | 阅读03｜文献翻译 | 术语一致性回扫 / 段落编号对齐 / 数字公式引用保护 |
| [product-arena-06-6d8cf72b](product-arena-06-6d8cf72b/) | 阅读10｜文献总结与结构化笔记 | 章节切分 / 知识条目去重归并 / 锚点覆盖校验 |
| [product-arena-09-0e8befd4](product-arena-09-0e8befd4/) | 阅读14｜Nanopublication | 断言拆解 / 证据绑定 / 受控词表 / 机器可读导出 |
| [product-arena-10-760d1a0b](product-arena-10-760d1a0b/) | 阅读15｜文献知识图谱构建 | 实体关系抽取 / 别名归一 / 证据锚定 / 查询运行器 |

## 说明

- 每个目录内的 `SKILL.md` 为 Skill 本体，含合法 `name`/`description` frontmatter、使用与方法说明、最小调用示例（示例，非正式案例结果）。
- `scripts/` 下为纯 Python 3 标准库脚本，均带 `--self-test`（退出码 0）。
- 本仓库不含任何密钥、不含评测答案/白板；正式测评案例由平台提供。
