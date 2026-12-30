# 把立绘拆成会动的层

只在做素材时用，不进安装包。全部在本机算，不上传图片。初汐的 102 层和 30 张眨眼图就是这样来的。

需要：[See-through](https://github.com/shitagaki-lab/see-through)（代码 Apache-2.0，模型 OpenRAIL++）、本机的 ComfyUI 和 Animagine XL 4.0 Opt、约 16 GB 显存。在一个工作文件夹里依次运行，立绘放在 `in/tide.png`：

1. `see_through.py in/tide.png 1024 24 42 out/full`：先拆出大块（后发、脸、脖子、袖子）和被挡住的部分，再缩回立绘大小放进 `st/`。AMD 显卡要用 `lean.py` 里的两处设置，否则显存会溢出，卷积会反复编译。
2. `cut_fine.py`：沿线稿细切。`MARKS` 里是每个部件的标记，换衣装就改这里。结果另存为 `out/fine_raw.npy`。
3. `plates.py`：按前后排好，算出哪里被挡住。
4. `fill.py`：用 ComfyUI 补画。只垫头发，衣服不能垫 See-through 的整件上衣，不然蝴蝶结会有两个。
5. `export.py`：合成各层和 `parts.txt`，并报告叠回去和原图差多少。
6. `blink.py paint`、`lids.py`：画 30 张慢慢眨眼的图，只取眼皮和睫毛。
7. `eyes.py`：重画一双六倍大的眼睛，两只眼用同一颗眼珠。
8. `behind.py`：把脸颊和手后面的头发画完整，不留漏缝。
9. 侧头：测试 `Her_turns_can_be_laid_out`（设 `USERDIVE_TURNS` 和 `USERDIVE_PICTURES`）排出左右各 60 张底稿，`turn.py` 让 ComfyUI 画，`steady.py` 消闪，`bake.py` 贴回各层。

每一步都要放大看图。最容易出错的地方：手指之间不能有头发，花饰外面不能有头发，眼白上不能留眼珠的轮廓。
