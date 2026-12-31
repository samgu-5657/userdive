import { dotnet } from './_framework/dotnet.js'

const agent = navigator.userAgent
const phone = /Android|iPhone|iPad|Mobile/.test(agent)

globalThis.userdive = {
  system: () => phone ? '' : /Windows/.test(agent) ? 'windows' : /Mac OS X/.test(agent) ? 'macos' : /Linux|CrOS/.test(agent) ? 'linux' : '',
  part: () => location.hash.slice(1),
  calm: () => matchMedia('(prefers-reduced-motion: reduce)').matches,
  ready: () => {
    const first = document.getElementById('first')
    first.classList.add('gone')
    setTimeout(() => first.remove(), 500)
  },
}

const bar = document.getElementById('bar')
try {
  const runtime = await dotnet
    .withModuleConfig({ onDownloadResourceProgress: (done, all) => { if (all) bar.style.transform = `scaleX(${done / all})` } })
    .withApplicationArgumentsFromQuery()
    .create()
  await runtime.runMain(runtime.getConfig().mainAssemblyName, [])
} catch (e) {
  console.error(e)
  document.getElementById('note').textContent = '这个浏览器没能打开动画版页面。下载和说明都在 GitHub 上。'
}
