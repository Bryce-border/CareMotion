import './fall-panel.css'

export type TemporalData = {source?:string, state?:string, label?:string, score?:number, frames?:number, windowSeconds?:number, ms?:number}
const states:Record<string,string> = {
  idle:'模型已加载 · 等待 CareMotion 共享画面', unavailable:'未收到时序状态，请检查电脑端版本',
  ready:'时序分类已就绪', missing:'画面未检测到人体', multiple:'检测到多人，暂停分类',
  partial:'姿态信息不足，重新等待', paused:'画面质量或跟踪中断，暂停模型',
  loading:'正在加载模型或处理首帧', weights:'电脑缺少模型文件，请检查权重目录',
  mismatch:'权重校验失败，请检查模型版本', runtime:'电脑缺少 ONNX 推理依赖',
  error:'时序分析不可用，CAM 原有提醒仍保留', off:'电脑时序模型已关闭'
}
const labels:Record<string,string> = {normal:'正常动作',falling:'疑似跌倒动作',fallen:'疑似倒地姿态'}
export function FallPanel({data,board}:{data?:TemporalData,board?:TemporalData}) {
  const failed=board && ['error','weights','runtime','mismatch'].includes(board.state||'')
  const d=failed?data:(board||data)
  const native=d?.source==='cam' 
  const key=d?.state||'unavailable'
  const text=key==='warming'?`正在积累有效姿态 · ${d?.frames??0}/30 帧`:states[key]||'暂时无法判断'
  return <section className="fallPanel" aria-label="开源时序跌倒分析">
    <header><div><b>开源时序跌倒分析</b><small>{native?'松果 CAM 本机 · LSTM 动态分析 + 姿态规则':'电脑端 ONNX · 不上传 · 仅限本地实验分析'}</small></div>
      <span className={key==='ready'?'ready':''}>{text}</span></header>
    {failed&&<p>CAM 时序模型不可用，本机已回退姿态规则。以下为电脑端状态。</p>}
    {native&&<p>疑似跌倒动作或低位姿态首次出现，即上报该 30 帧。持续横卧或倾斜：15 秒黄色预警，30 秒红色警报。</p>}
    {key==='ready'&&d?.label&&<div className="fallResult">
      <strong>{labels[d.label]||'无法判断'}</strong>
      <span>分类分数 {(100*(d.score||0)).toFixed(1)}%（非跌倒概率） · 连续帧 {d.frames}/30{d.windowSeconds!=null?` · 覆盖 ${d.windowSeconds.toFixed(2)} 秒`:null} · 时序推理 {(d.ms||0).toFixed(1)} ms</span>
    </div>}
    {key==='ready'&&<p>分类结果仅供参考。请核实异常动作，未收到提醒也不代表安全。</p>}
    <details><summary>模型来源与设备范围</summary>
      <p>bakhtiyorjondadajonov/fall-detection-vison · 版本 1e2bf261b93e · 教育与研究用途，未经 CareMotion 真实家庭验证。</p>
      {native?<p>姿态由 CAM 的 NPU 提取，LSTM 在 CAM 的 CPU 上执行。同一条轨迹独立分析。机身移动或跟踪中断会重置时序窗口。模型预热或不可用时，由原规则兜底。云复核需单独授权。</p>:<p>共享开始后，电脑 CPU 在本地运行 YOLO11n-Pose 和 LSTM。需要连续 30 帧有效单人姿态，多人、跟踪中断、过曝或机身晃动会重置进度。首次出现疑似跌倒或低位即上报 30 帧；快速下降并横卧符合确认条件时升级为红色警报。可选的 MiniCPM-V 云复核由 CAM 单独控制。</p>}
    </details>
  </section>
}
