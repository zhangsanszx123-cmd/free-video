<template>
  <footer class="border-t border-slate-200 bg-white pb-10 pt-12">
    <div class="mx-auto grid max-w-7xl gap-8 px-4 sm:px-6 md:grid-cols-4">
      <div class="md:col-span-2">
        <div class="flex items-center gap-2">
          <img src="/logo.svg" alt="" class="h-7 w-7" />
          <span class="text-lg font-extrabold">Free<span class="text-grad">Video</span></span>
        </div>
        <p class="mt-3 max-w-md text-sm leading-relaxed text-slate-500">
          FreeVideo 基于开源项目 <a href="https://github.com/yt-dlp/yt-dlp" target="_blank" rel="noopener" class="text-indigo-600 hover:underline">yt-dlp</a>
          构建，支持 1800+ 站点的视频、音频、字幕下载，以及 AI 视频总结与字幕翻译。
        </p>
        <p class="mt-3 max-w-md text-xs leading-relaxed text-slate-400">
          本站仅供个人学习与研究使用，请尊重版权，勿下载或传播未经授权的内容；下载内容的版权归原作者所有。本站不存储任何视频，临时文件 30 分钟后自动删除。
        </p>
      </div>
      <div>
        <h4 class="text-sm font-semibold text-slate-900">工具</h4>
        <ul class="mt-3 space-y-2 text-sm text-slate-500">
          <li><RouterLink to="/" class="hover:text-indigo-600">视频下载</RouterLink></li>
          <li><RouterLink to="/batch" class="hover:text-indigo-600">批量提取</RouterLink></li>
          <li><RouterLink to="/learn" class="hover:text-indigo-600">AI 学习工作台</RouterLink></li>
          <li><RouterLink to="/create" class="hover:text-indigo-600">AI 爆款创作</RouterLink></li>
          <li><RouterLink to="/ai" class="hover:text-indigo-600">字幕翻译</RouterLink></li>
        </ul>
      </div>
      <div>
        <h4 class="text-sm font-semibold text-slate-900">帮助</h4>
        <ul class="mt-3 space-y-2 text-sm text-slate-500">
          <li><RouterLink to="/#steps" class="hover:text-indigo-600">使用说明</RouterLink></li>
          <li><RouterLink to="/#faq" class="hover:text-indigo-600">常见问题</RouterLink></li>
          <li><RouterLink to="/pricing" class="hover:text-indigo-600">会员定价</RouterLink></li>
          <li><RouterLink to="/account/api/docs" class="hover:text-indigo-600">API 接入文档</RouterLink></li>
        </ul>
      </div>
    </div>
    <div class="mx-auto mt-10 flex max-w-7xl flex-col items-center gap-3 border-t border-slate-200 px-4 pt-6 text-center text-xs text-slate-500 sm:px-6">
      <span>© {{ new Date().getFullYear() }} FreeVideo · Powered by yt-dlp</span>
      <a href="https://beian.miit.gov.cn/" target="_blank" rel="noopener noreferrer" class="inline-flex min-h-11 items-center rounded text-sm font-semibold text-slate-700 underline decoration-slate-300 underline-offset-4 hover:text-indigo-600 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-indigo-600">皖ICP备2026045230号-1</a>
    </div>
  </footer>
</template>
