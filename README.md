# 手势风景 · 浏览器互动版

这是根据 `手势交互_手势骨架.10.toe` 制作的独立网页版本。网页直接使用当前工程的速写纸背景、树干与草地合成图、树叶、人物、云、鸟、四条音轨和手势识别模型。TouchDesigner `.toe` 工程本身不会在浏览器运行；网页中的互动由 JavaScript 重新实现。

## 打开

在本目录运行：

```powershell
python -m http.server 8765
```

然后在浏览器打开 `http://localhost:8765/`。点击“开启摄像头并进入”，允许摄像头权限。也可点“先用鼠标体验”。鼠标模式下，按住拖动树叶或人物；按住 Shift 移动鼠标模拟张掌挥手，按住鼠标并按 F 模拟握拳。

## 公网发布

把本目录的 `index.html`、`app.js`、`style.css`、`config.json`、`assets/` 和 `vendor/` 上传到支持静态网页的 HTTPS 托管服务，例如 GitHub Pages、Cloudflare Pages 或 Netlify。ZIP 包解压后这些文件应位于站点根目录。摄像头需要安全上下文（HTTPS 或 localhost）和访问权限；网页不上传摄像头图像。

## 互动

- 食指触碰并移动树叶，整组随动，松开后回到树冠。
- 食指指向人物，人物缓慢聚拢；未操作时各自左右游走。
- 云自动从右向左移动。在云附近由张掌变握拳，云化为碎片并触发渐弱的风声。
- 在鸟群附近快速张掌挥手，鸟四散飞走，等待后在原位渐显。
- 画面绘制手部骨架。四条音轨保留，树叶与人物移动时音量增加。

第一次进入会加载本地约 8 MB 的手势模型和 MediaPipe WebAssembly。`vendor/` 来自 `@mediapipe/tasks-vision` 1.5.0；其授权文件为 `vendor/LICENSE` 和 `vendor/NOTICE`。
