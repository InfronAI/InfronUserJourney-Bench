// Only public catalogue, docs and approved paths can enter an evidence log.
// Strip fragments except for known section names. Never store custom account URLs.
export const origin='https://openrouter.ai';
const docs=/^\/docs(?:\/[a-zA-Z0-9_.-]+)*\/?$/;
const model=/^\/(?:fish-audio|microsoft|meta|z-ai|anthropic|google|openai|qwen|amazon|alibaba|stepfun|klingai|prime-intellect|black-forest-labs|bytedance|sourceful|stabilityai|deepgram|mistralai|minimax|elevenlabs|kwaivgi|inworld|nvidia|together|resemble-ai|azure|deepinfra|baidu|ai21|cohere|x-ai|meta-llama)(?:\/[a-zA-Z0-9_.:-]+){0,2}$/;
const catalog=/^\/(?:|models|models\/free|pricing|providers|rankings|provider\/[a-zA-Z0-9_.-]+|collections\/[a-zA-Z0-9_.-]+|compare|discover|compare\/[a-z0-9_.:-]+\/[a-z0-9_.:-]+)$/;
const privateValue=/@|\b(?:sk-|(?:user|org|sess|ws|gen|req)[_-])[a-z0-9_-]{8,}|^[0-9]{6}$/i;
export function route(url) {
  const u=new URL(url);
  if(u.origin!==origin||u.username||u.password||![docs,model,catalog].some(rx=>rx.test(u.pathname)))throw Error('Outside permitted site or path');
  const clean=new URLSearchParams();
  for(const [k,v] of u.searchParams) {
    if(/token|pass|secret|email|auth|code|key|organization|workspace|identifier|session/i.test(k)||privateValue.test(v)) throw Error('Private route');
    if(/^(q|s|active|discount|filter|sort|sort_by|free|type|output_modalities|input_modalities|order|order_by|supported_parameters|fmt|output_modality|modalities|providers|pricing|max_price|max_output_price)$/.test(k)
       &&/^[\w +._:/,-]{1,64}$/.test(v))clean.append(k,v);
  }
  const anchor=/^#(?:providers|pricing|performance|faq|api|supported-parameters|model-parameters|examples|limits|rate-limits|handling-429-errors)$/.test(u.hash)?u.hash:'';
  return u.pathname+(clean.size?'?'+clean:'')+anchor;
}
