# CoRA · 上下文低秩适配

**模型可以换，经验留下来。**

CoRA 是一个实验性的 Rust 工具。它从带有正确答案的示例中学习，在本地挑选一篇适用的操作指南。匹配不明确时，它会保留原问题。只要能接收文本，同一份指南就可以提供给本地模型和闭源 API。实际效果需要分别测试。

## 本地试用

使用 Rust 1.95，在项目根目录运行以下命令。Windows 建议使用 MSVC 工具链。请使用新的输出路径。

```sh
cargo run --locked -- init demo
cargo run --locked -- train --dataset demo/train.jsonl --knowledge demo/knowledge --output demo/checkpoint
cargo run --locked -- pack demo/checkpoint --output demo/build.cora
cargo run --locked -- query demo/build.cora --input "LNK2019" --scores
cargo run --locked -- evaluate demo/build.cora --dataset demo/heldout.jsonl
```

示例会返回 `link.md`，其中包括如何检查缺失符号。演示数据为英文合成案例。当前分词器对没有空格的中文支持有限。路由准确率不能代表模型解决实际任务的能力。

## 文件与安全

`.cora` 是一个 ZIP 文件，包含标准 SafeTensors 权重、配置、词表、OKF 文档、使用说明、授权信息和校验清单。权重适配的是外部检索器，无法直接装入 Qwen 等模型的神经网络层。工具默认在本地运行，不会调用模型服务。

词表和知识文档对拿到文件的人可见。只使用经过授权、脱敏、可验证的示例。应用程序必须独立控制工具权限、令牌预算和最终验证。

[英文说明](README.md) · [格式规范](spec/README.md) · [编写指南](docs/guide.md)


## 检索实验

在 [159 个合成测试用例](benchmarks/results.json)中，词项匹配答对 136 个，BM25 答对 130 个，CoRA 答对 125 个，均计入正确拒答。目录和压缩包给出的选择全部一致。这次实验没有测量大模型完成任务的能力。
