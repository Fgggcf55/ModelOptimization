R322 开发快照
=============

此分支以 cad-round-321 为基线。以下命令在检出本备份分支的仓库中还原完整的本地开发历史、代码、实验件和验证记录。

```sh
git bundle verify backup/r322-checkpoint.bundle
git fetch backup/r322-checkpoint.bundle refs/heads/cad-round-322:refs/heads/restored-r322
git switch restored-r322
git rev-parse HEAD
```

恢复后的提交为 `c631cdf23dff56f5126702dafa03d4c6b0fb50d7`。原始 STEP、大型中间网格和 Python 运行环境保存在测试电脑上。
