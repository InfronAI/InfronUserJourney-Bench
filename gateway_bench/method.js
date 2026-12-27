function methodPage(){
  const rules=[
    ['限定任务','先代入角色，带着问题查找、换入口、回访。连续探索 1–3 分钟，至少 20 个不同页面、20 次有效点击。遇到权限或费用边界就停止。',
      [['entry','起点'],['selection','模型选择'],['workloads','工作量'],['budget','操作上限']]],
    ['记录证据','按路径去重，回访和页内切换只计点击。滚动、刷新、等待不计数。自动化探索与功能核验分别留证，录像和建议对应到具体操作。',
      [['route','查找路径'],['reading','阅读与操作'],['stop','授权与隐私']]],
    ['逐项判定','逐条核对业务条件。三条条件都要取得实测值，并核对必要的后台、对照与恢复证据。失败的操作也要查清原因和影响。',[['grading','产品能力与体验'],['ambiguity','证据冲突']]],
    ['比较记录','先核对环境、权限、输入和模型。录像时长包含阅读与等待。未记录的指标留空，跨批次查看时保留各自的条件与时间。',
      [['comparability','可比条件'],['effort','操作与用时'],['friction','操作观察']]]
  ];
  const methods=[
    ['用例设计','根据功能选择等价类、边界值、决策表或状态转换。记录已验证的输入类别、边界点、规则组合或状态转换数，除以计划覆盖数。未验证的项保留在分母中。',
     'ISTQB · 黑盒测试技术','https://istqb.org/wp-content/uploads/2024/11/ISTQB_CTFL_Syllabus_v4.0.1.pdf#page=39'],
    ['业务验收','用典型任务、边界条件和失败样本复测。只改变一个因素，分别校验结构、内容和工具结果。任务里的数字是本项目的验收目标。',
     'OpenAI · 模型评测实践','https://developers.openai.com/api/docs/guides/evaluation-best-practices'],
    ['请求质量','以本项关联的去重请求数为分母，分别统计 HTTP 200、业务判据全部满足、已匹配账单的笔数。按成功与失败分别观察时延，并核对流量与资源上限。',
     'Google SRE · 监测分布式系统','https://sre.google/sre-book/monitoring-distributed-systems/'],
    ['证据关联','按对象、项目、时区和请求标识关联客户端、后台日志与费用。区分发生和可见时间。有跟踪信息时对照 TraceId 和 SpanId，导出使用脱敏编号。',
     'OpenTelemetry · 日志数据模型','https://opentelemetry.io/docs/specs/otel/logs/data-model/']
  ];
  return `<div class="directory-top"><h1>评测方法</h1></div>
    ${coverageTable()}
    <div class="method-grid">${rules.map(([name,summary,items],i)=>`<section class="panel panel-body">
      <h2><span class="choice-index">${i+1}</span> ${name}</h2><p>${esc(summary)}</p>
      <details><summary>${['任务约束','取证规则','判定规则','比较口径'][i]}</summary>
      ${items.map(([key,label])=>`<h3>${label}</h3><p>${esc(S.controls[key])}</p>`).join('')}
      </details></section>`).join('')}
    </div>
    <section class="panel panel-body qa-method"><h2>量化与取证</h2>
      <p>先固定输入与预期，再做对照、核查后台和复测。跨任务汇总费用按请求编号去重。单次回执或局部录像只能支持实际观察到的环节。</p>
      ${methods.map(([title,body,label,url])=>`<details><summary>${title}</summary><p>${body}</p>${ext(url,label)}</details>`).join('')}
    </section>`;
}
