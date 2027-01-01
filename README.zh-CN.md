# Hone

[English](README.md) | 简体中文

**让编程 agent 像做实验一样优化程序。** 你用一句话给出目标，它反复尝试不同的想法，给每个版本打分，留下有效的改动，最后用没见过的数据确认结果。

## 实际结果

[On a String](https://github.com/from-idea-to-product/on-a-string) 是一个从练球视频里找出挥杆的 iPhone app，它的每次检测改动都用 Hone 来做。在八段真实练习上：

| 目标 | 之前 | 之后 |
|---|---|---|
| 误留的空挥 | 9 | 0 |
| 没有声音时保留的击球 | 100 个中 68 个 | 101 个中 97 个 |
| 在 Mac 上分析一次练习的时间 | 124 秒 | 13 秒 |

## 安装

| Agent | 命令 |
|---|---|
| 任何支持 skill 的 agent | `npx skills add botengyao/hone` |
| Claude Code | `claude plugin marketplace add botengyao/hone`<br>`claude plugin install hone@botengyao` |
| Codex | `codex plugin marketplace add botengyao/hone`<br>`codex plugin add hone@botengyao` |

也可以把 [`skills/hone`](skills/hone) 复制到 agent 的 skill 文件夹。生成报告只需要 Python 3.9 或更新版本。

## 使用

```text
用 hone 让请求解析快一倍，内存不能增加。
```

```text
用 hone 提高缓存命中率，跑 200 次迭代。
```

不指定预算时，大约两小时后停止。最适合能用一条命令在几秒内测出结果的问题。普通的 bug 修复和重构不需要它。

## 它怎么工作

1. **定义成功**：记录起点、目标，以及哪些不能变差。
2. **建立快速循环**：一条命令完成构建、打分和记录。
3. **搜索**：找出限制结果的环节，列出不同的思路，至少实际尝试三种。
4. **吸收和压缩**：把修好的失败变成测试，再去掉不再值得保留的改动。
5. **用没用过的数据测一次**，给出三种结论之一：已验证、需要你决定、没有合格的改进。

有些规则始终有效：agent 不能改你的测试和评分，不能放宽目标，不能把早期结果说成已验证，也不能隐瞒失败的尝试。

## 报告

每次迭代都记录在 `.hone/runs.jsonl`。脚本据此生成 `report.html`，里面的交互曲线会显示每次迭代改了什么；还会生成可以放进 PR 的 `report.md` 和 `curve.svg`。

结论由脚本根据测量数据算出，agent 不能在报告里把自己的结果标成“已验证”。但它仍可能记错数字，所以重要的结果请核对原始数据。报告默认是英文，也支持中文。

## 局限

- 目前还没有对照实验比较同一个 agent 使用和不使用 Hone 的差别。
- 它让结果更可信，但好想法仍然取决于模型，以及它对你项目的了解。
- 构建慢会限制搜索。每次迭代五分钟的话，200 次大约要 17 小时。

## 致谢

Hone 基于 Heuristic Learning 的思路，来自翁家翌的 [Learning Beyond Gradients](https://trinkle23897.github.io/learning-beyond-gradients/) 和 [Beating Neural Nets with Code](https://trinkle23897.github.io/beating-neural-nets/)。迭代曲线的形式受第二篇文章的图表启发。

## 许可证

[MIT](LICENSE)
