import './pose-quality.css'

export type Quality = {
  quality?: 'tracking'|'partial'|'temporarily_lost'|'lost'|'blocked'
  reason?: string
  score?: number|null
  validPoints?: number
  fps?: number|null
  shareFps?: number|null
  inferenceMs?: number|null
  trackSeconds?: number
  lostSeconds?: number|null
}

const labels = {tracking:'姿态已确认',partial:'姿态待确认',temporarily_lost:'短暂丢失',lost:'未跟踪到人',blocked:'暂停判断'}
const reasons: Record<string,string> = {
  no_target:'未取得可信人体框，请检查是否离开画面或被家具遮挡。',
  weak:'检测分数偏低，仅尝试关联已有轨迹，不判断动作。',
  keypoints:'肩、髋或腿部信息不足，请尽量让全身入镜。',
  small:'目标太小，请缩短拍摄距离或调整机位。',
  transition:'原始与平滑姿态不一致，等待后续画面。',
  confirming:'正在确认动作，单帧姿态不会触发提醒。',
  moving:'机身正在移动，请固定设备。',
  overlap:'人体框重叠或轨迹不明确，分开后重新建立观察。',
  multiple:'检测到多人，恢复单人画面后重新跟踪。',
  overexposed:'画面过亮，请调整曝光。',
  model_error:'未取得本地姿态推理结果，请检查板端模型。'
}

export function qualityLabel(q:Quality){return q.quality && labels[q.quality]}

export function PoseQuality({data:q}:{data:Quality}) {
  if(!q.quality) return null
  const tracking = q.quality==='tracking'
  const metrics = [
    ['检测分数', q.score==null?'—':q.score+'%'],
    ['有效关键点', q.score==null||q.quality==='blocked'?'—':(q.validPoints??0)+' / 17'],
    ['分析帧率', q.fps==null?'—':q.fps.toFixed(1)+' fps'],
    ...('shareFps' in q?[['共享帧率',q.shareFps==null?'—':q.shareFps.toFixed(1)+' fps']]:[]),
    ['姿态推理耗时', q.inferenceMs==null?'—':q.inferenceMs.toFixed(1)+' ms'],
    ['跟踪时长', q.trackSeconds==null?'—':q.trackSeconds.toFixed(1)+' s'],
    ['距有效姿态', q.lostSeconds==null?'—':q.lostSeconds.toFixed(1)+' s']
  ]
  return <section className={'poseQuality '+(tracking?'confirmed':'')} aria-label="感知质量">
    <header><strong>感知质量</strong><span>{qualityLabel(q)}</span></header>
    {!tracking&&<p>{q.quality==='temporarily_lost'?'暂时保留轨迹，不用预测位置判断动作。':reasons[q.reason||'']||'当前无法判断姿态。'}</p>}
    <details><summary>查看识别指标</summary>
      <dl>{metrics.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
      <small>检测分数只表示人体框的置信度，不是跌倒概率。分析帧率是 CAM 处理速度，共享帧率是板端向桥接服务发送的速度，不代表手机显示帧率。</small>
    </details>
  </section>
}
