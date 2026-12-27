// Real-site browser interaction probes directly targeting https://infron.ai via ego-browser.
// Strictly read-only / guest mode: never submits credentials, never triggers paid inference,
// and immediately aborts with blocked=true if any anti-bot/CAPTCHA gate is encountered.

import { writeFile, mkdir } from "node:fs/promises";
import { join } from "node:path";

import {guard, guarded, recordTab, requireVisitor} from './recorder.mjs';
import {rename} from 'node:fs/promises';

async function safeGoto(page, url) {
  try {
    await page.goto(url);
  } catch (err) {
    if (!/navigation committed/i.test(err?.message || "")) throw err;
  }
}

function makeRecorder(page, startedAt) {
  const steps = [];
  return {
    steps,
    async log(action, detail = "") {
      let url = "";
      try { url = await page.url(); } catch {}
      steps.push({
        seq: steps.length + 1,
        ms: Date.now() - startedAt,
        action,
        url,
        detail: String(detail).slice(0, 260),
      });
    },
  };
}

export const PROBES = {
  async L01_landing_tabs_and_routes(page, rec) {
    await safeGoto(page,"https://infron.ai/");
    await page.waitForTimeout(2400);
    await rec.log("goto", "打开 https://infron.ai/ 官网首页");
    const initInfo = await page.evaluate(() => ({
      tabs: [...document.querySelectorAll("[role=tab]")].map(t => t.innerText.trim()).filter(Boolean),
      framerLeak: Boolean(
        [...document.querySelectorAll("button")].some(b => b.innerText.trim() === "Edit Content") ||
        document.querySelector("iframe[src*='framer.com/edit']")
      ),
    }));
    await rec.log("inspect_tabs", `体验标签: ${initInfo.tabs.join(", ")}`);

    const partners = {};
    for (const name of ['Claude', 'Gemini']) {
      await page.click(`loc=role:button[name='${name}']`);
      const pattern = name === 'Claude' ? 'AWS Bedrock' : '(?:Google (?:Cloud|Vertex AI)|Vertex AI)';
      await page.waitForFunction(p => new RegExp(p, 'i').test(document.body.innerText),pattern,{timeout:4000});
      partners[name] = await page.evaluate(p=>document.body.innerText.match(new RegExp(p,'i'))?.[0] || '',pattern);
      await rec.log("click_partner_route", name+' → '+partners[name]);
    }
    for (const tabName of ["Service tiers", "Custom inference", "Partnerships"]) {
      await page.click(`loc=role:tab[name='${tabName}']`);
      await page.waitForFunction(name => [...document.querySelectorAll('[role=tab]')].some(t=>
        t.innerText.trim()===name && (t.getAttribute('aria-selected')==='true'||t.dataset.state==='active')),
        tabName,{timeout:4000});
      await rec.log("switch_tab", `切换首页体验标签 → ${tabName}`);
    }

    await page.click("loc=role:link[name='Explore models']");
    await page.waitForTimeout(2000);
    const marketplaceUrl = await page.url();
    await rec.log("navigate_explore", `进入模型市场 -> ${marketplaceUrl}`);

    return {
      output: {
        experience_tabs: initInfo.tabs,
        claude_partner_cloud: partners.Claude,
        gemini_partner_cloud: partners.Gemini,
        marketplace_url: marketplaceUrl,
      },
      ux_signals: { has_framer_edit_leak: initInfo.framerLeak },
      ux_evidence: {
        has_framer_edit_leak: initInfo.framerLeak
          ? "首页 DOM 检出 button('Edit Content') / iframe[src*='framer.com/edit']"
          : "",
      },
    };
  },

  async L02_redirects_and_footer_deeplinks(page, rec) {
    await safeGoto(page,"https://infron.ai/models/discounted");
    await page.waitForTimeout(2200);
    const discountRedirectUrl = await page.url();
    await rec.log("goto_redirect", `/models/discounted 重定向至 ${discountRedirectUrl}`);

    await safeGoto(page,"https://infron.ai/models?category=Text+to+Image");
    await page.waitForTimeout(2300);
    const categoryLinkUrl = await page.url();
    const check = await page.evaluate(() => {
      const headings = [...document.querySelectorAll("h3")].slice(0, 6).map(h => h.innerText.trim());
      const active = [...document.querySelectorAll('button,[role=tab]')].find(el=>
        /^(All|Text|Image|Video|Audio)$/i.test(el.innerText.trim()) &&
        (el.getAttribute('aria-selected')==='true' || el.getAttribute('aria-pressed')==='true' ||
         el.dataset.state==='active' || /\b(?:active|selected|bg-primary|bg-foreground)\b/.test(el.className)));
      const modes = [...document.querySelectorAll('h3')].slice(0,6).map(h=>{
        const card=h.closest('article,a,[data-modality]')||h.parentElement?.parentElement;
        return card?.dataset.modality || card?.innerText?.match(/(?:^|\n)(Image|Video|Audio|Text|Text to Image)(?:\n|$)/i)?.[1] || '';
      });
      const tab = active?.innerText.trim();
      const known = tab && (tab!=='Image' || (modes.length && modes.every(Boolean)));
      return { headings, tab, modes, filteredToImageOnly: known ? tab==='Image' && modes.every(m=>/image/i.test(m)) : null };
    });
    if (check.filteredToImageOnly === null) throw new Error('无法同时确认激活标签与卡片模态');
    await rec.log("check_footer_deeplink", `?category=Text+to+Image 首屏模型: ${check.headings.slice(0, 3).join("; ")}`);

    return {
      output: {
        discount_redirect_url: discountRedirectUrl,
        category_link_url: categoryLinkUrl,
        category_filter_applied: check.filteredToImageOnly,
      },
      ux_signals: { category_param_ignored: !check.filteredToImageOnly },
      ux_evidence: {
        category_param_ignored: !check.filteredToImageOnly
          ? `URL=${categoryLinkUrl} 标签=${check.tab} 模态=${check.modes.join(",")} 首屏: ${check.headings.slice(0, 4).join(" | ")}`
          : "",
      },
    };
  },

  async L03_marketplace_search_disambiguation(page, rec) {
    await safeGoto(page,"https://infron.ai/models");
    await page.waitForTimeout(2300);
    await rec.log("goto", "打开 https://infron.ai/models");

    const searchSel = "css=input[placeholder='Search Models ...']";
    await page.click(searchSel);
    await page.fill(searchSel, "glm-5.2");
    await page.waitForTimeout(1000);
    const instantText = await page.evaluate(() => {
      const input = document.querySelector("input[placeholder='Search Models ...']");
      const container = input?.closest("div")?.parentElement;
      return container?.innerText?.trim()?.replace(/\s+/g, " ")?.slice(0, 160) || "";
    });
    await rec.log("type_slug_no_enter", `输入 glm-5.2 即时下拉反馈: ${instantText}`);

    await page.keyboard.press("Enter");
    await page.waitForTimeout(1400);
    const enterUrl = await page.url();
    const topTwo = await page.evaluate(() =>
      [...document.querySelectorAll("h3")].slice(0, 2).map(h => h.innerText.trim())
    );
    await rec.log("press_enter_search", `回车跳转 ${enterUrl} -> ${topTwo.join(" , ")}`);

    await page.fill(searchSel, "zzznomodel999");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(1100);
    if (await page.evaluate(()=>document.querySelectorAll("main h3").length>0))
      throw new Error("无匹配查询仍有搜索结果");
    await rec.log("empty_state_probe", "测试无匹配词 zzznomodel999");
    await page.fill(searchSel, "");
    await page.keyboard.press("Enter");
    await page.waitForFunction(()=>!new URL(location.href).searchParams.get("q") &&
      !document.querySelector("input[placeholder='Search Models ...']")?.value &&
      document.querySelectorAll("h3").length>=5,undefined,{timeout:5500});
    const recoveredCount = await page.evaluate(() => document.querySelectorAll("h3").length);
    await rec.log("clear_recover", `清空恢复默认列表，首屏模型卡片数=${recoveredCount}`);

    const falseEmpty = /no models found/i.test(instantText) && topTwo.length > 0;
    const fastFirst = topTwo.length >= 2 && /fast/i.test(topTwo[0]) && !/fast/i.test(topTwo[1]);
    return {
      output: {
        instant_dropdown_text: instantText,
        enter_search_url: enterUrl,
        top_two_models: topTwo,
        recovered_after_clear: recoveredCount >= 5,
      },
      ux_signals: {
        autocomplete_false_empty: falseEmpty,
        fast_variant_out_ranks_exact: fastFirst,
      },
      ux_evidence: {
        autocomplete_false_empty: falseEmpty ? `即时弹窗="${instantText}"，但回车 ${enterUrl} 检出 [${topTwo.join(", ")}]` : "",
        fast_variant_out_ranks_exact: fastFirst ? `排序结果: #1 ${topTwo[0]} > #2 ${topTwo[1]}` : "",
      },
    };
  },

  async L04_modality_tabs_and_quick_pills(page, rec) {
    await safeGoto(page,"https://infron.ai/models");
    await page.waitForTimeout(2300);
    await rec.log("goto", "打开模型市场默认视图");

    await page.click("button:text-is('Video')");
    await page.waitForTimeout(1300);
    const videoUrl = await page.url();
    const videoModels = await page.evaluate(() =>
      [...document.querySelectorAll("h3")].slice(0, 3).map(h => h.innerText.trim())
    );
    await rec.log("click_video_tab", `${videoUrl} -> ${videoModels.join(" | ")}`);

    await page.click("button:text-is('Image')");
    await page.waitForTimeout(1300);
    const imageUrl = await page.url();
    const imageModels = await page.evaluate(()=>[...document.querySelectorAll("h3")].slice(0,3).map(h=>h.innerText.trim()));
    await rec.log("click_image_tab", `切换 Image 标签 -> ${imageUrl}`);

    await page.click("button:text-is('All')");
    await page.waitForTimeout(1000);
    await page.click("loc=role:button[name='Free Models']");
    await page.waitForTimeout(1300);
    const freeCount = await page.evaluate(() =>
      [...document.querySelectorAll("h3")].filter(h => !["PRODUCT", "DEVELOPER", "RESOURCES", "CONTACT"].includes(h.innerText.trim())).length
    );
    await rec.log("click_free_models", `激活 Free Models 快捷胶囊，匹配卡片数=${freeCount}`);

    return {
      output: {
        video_tab_url: videoUrl,
        video_models: videoModels,
        image_tab_url: imageUrl,
        image_models: imageModels,
        free_filter_count: freeCount,
      },
      ux_signals: {},
      ux_evidence: {},
    };
  },

  async L05_table_view_and_filters_panel(page, rec) {
    await safeGoto(page,"https://infron.ai/models");
    await page.waitForTimeout(2300);
    const cardHasModality = await page.evaluate(() =>
      [...document.querySelectorAll("button")].some(b => b.innerText.trim() === "Video" && b.offsetHeight > 0)
    );
    await rec.log("check_card_view", `Card 视图 Video 模态按钮可见=${cardHasModality}`);

    await page.click("loc=role:button[name='Table']");
    await page.waitForTimeout(1100);
    const tableState = await page.evaluate(() => ({
      headers: [...document.querySelectorAll("th")].map(th => th.innerText.trim()).filter(Boolean),
      videoVisible: [...document.querySelectorAll("button")].some(b => b.innerText.trim() === "Video" && b.offsetHeight > 0),
    }));
    await rec.log("switch_table_view", `表头=[${tableState.headers.join(", ")}], 模态栏可见=${tableState.videoVisible}`);

    const panels = () => [...document.querySelectorAll("[role=dialog],[data-state=open],aside")].filter(el=>
      el.offsetHeight>0 && /Context Length|Pricing|Max Output|Filter options/i.test(el.innerText)).length;
    const initialPanels = await page.evaluate(panels);
    await page.click("loc=role:button[name='Filters']");
    await page.waitForTimeout(800);
    const filtersOpened = (await page.evaluate(panels)) > initialPanels;
    await rec.log("open_filters", `打开 Filters 高级筛选面板=${filtersOpened}`);

    const hidesModality = cardHasModality && !tableState.videoVisible;
    return {
      output: {
        table_headers: tableState.headers,
        modality_tabs_visible_in_table: tableState.videoVisible,
        filters_panel_opened: filtersOpened,
      },
      ux_signals: { table_hides_modality_tabs: hidesModality },
      ux_evidence: {
        table_hides_modality_tabs: hidesModality
          ? "Card 视图包含 All/Text/Image/Video/Audio 模态切换栏，切至 Table 视图后该栏从 DOM 中移除"
          : "",
      },
    };
  },

  async L06_marketplace_back_navigation_state(page, rec) {
    await safeGoto(page,"https://infron.ai/models");
    await page.waitForTimeout(2200);
    const searchSel = "css=input[placeholder='Search Models ...']";
    await page.fill(searchSel, "glm-5.2");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(1400);
    await rec.log("search_filter", `检索过滤 -> ${await page.url()}`);

    await page.click("text=\"Z.AI: GLM 5.2\" >> nth=0");
    await page.waitForTimeout(2200);
    const detailUrl = await page.url();
    await rec.log("open_detail", `进入模型详情 -> ${detailUrl}`);

    await page.evaluate(() => history.back());
    await page.waitForTimeout(2000);
    const returnedUrl = await page.url();
    const backState = await page.evaluate(() => {
      const input = document.querySelector("input[placeholder='Search Models ...']");
      const headings = [...document.querySelectorAll("h3")].map(h => h.innerText.trim()).filter(h=>!["PRODUCT","DEVELOPER","RESOURCES","CONTACT"].includes(h));
      return {
        inputVal: input ? input.value : "",
        headings,
        filtered: headings.length > 0 && headings.every(h => /GLM[\s-]*5\.2\b/i.test(h)),
      };
    });
    await rec.log("browser_back", `后退至 ${returnedUrl}, input="${backState.inputVal}", 首屏=${backState.headings.join(" | ")}`);

    const desynced = returnedUrl.includes("q=glm-5.2") && backState.inputVal.trim() !== "glm-5.2";
    return {
      output: {
        detail_url: detailUrl,
        returned_url: returnedUrl,
        input_value_preserved: backState.inputVal.trim() === "glm-5.2",
        results_still_filtered: backState.filtered,
      },
      ux_signals: { search_input_desynced: desynced },
      ux_evidence: {
        search_input_desynced: desynced
          ? `后退后 URL="${returnedUrl}"，但搜索输入框 value="${backState.inputVal}"`
          : "",
      },
    };
  },

  async L07_collections_hub_and_discounted(page, rec) {
    await safeGoto(page,"https://infron.ai/collections");
    await page.waitForTimeout(2200);
    const titles = await page.evaluate(() =>
      [...document.querySelectorAll("a[href*='/collections/'] h2, a[href*='/collections/'] h3")].map(h => h.innerText.trim()).filter(Boolean)
    );
    await rec.log("inspect_collections", `专题数=${titles.length}: ${titles.slice(0, 4).join(", ")}`);

    await page.click("css=a[href*='/collections/discounted-models'] >> nth=-1");
    await page.waitForTimeout(2200);
    const discountedUrl = await page.url();
    const hasTable = await page.evaluate(() =>
      [...document.querySelectorAll("button")].some(b => b.innerText.trim() === "Table") &&
      [...document.querySelectorAll("button")].some(b => b.innerText.trim() === "List")
    );
    await rec.log("enter_discounted", `进入折扣专题 ${discountedUrl}, List/Table 切换=${hasTable}`);

    if (hasTable) {
      await page.click("loc=role:button[name='Table']");
      await page.waitForTimeout(700);
      await rec.log("toggle_table", "切换折扣专题至 Table 视图");
    }
    await page.fill("css=input[placeholder='Search model...']", "kimi");
    await page.waitForTimeout(700);
    await rec.log("filter_in_collection", "在折扣专题内按关键词 kimi 过滤");

    await page.click("text=\"Collections\" >> nth=0");
    await page.waitForTimeout(1600);
    const breadcrumbReturnUrl = await page.url();
    await rec.log("breadcrumb_back", `点击面包屑返回 ${breadcrumbReturnUrl}`);

    return {
      output: {
        collection_titles: titles,
        discounted_url: discountedUrl,
        has_table_toggle: hasTable,
        breadcrumb_return_url: breadcrumbReturnUrl,
      },
      ux_signals: {},
      ux_evidence: {},
    };
  },

  async L08_providers_directory_and_drilldown(page, rec) {
    await safeGoto(page,"https://infron.ai/providers");
    await page.waitForFunction(
      () => [...document.querySelectorAll("div,span,p")].some(e => /^\d+\s+Providers$/i.test(e.innerText.trim())),
      undefined,
      { timeout: 12000 }
    );
    const totalText = await page.evaluate(() =>
      [...document.querySelectorAll("div,span,p")].map(e => e.innerText.trim()).find(t => /^\d+\s+Providers$/i.test(t)) || ""
    );
    await rec.log("inspect_providers", `供应商目录初始计数: ${totalText}`);

    await page.fill("css=input[placeholder='Search Providers...']", "Baidu");
    await page.waitForTimeout(900);
    const filteredText = await page.evaluate(() =>
      [...document.querySelectorAll("div,span,p")].map(e => e.innerText.trim()).find(t => /^\d+\s+Providers?$/i.test(t)) || ""
    );
    await rec.log("search_provider", `搜索 Baidu 后计数文案: ${filteredText}`);

    await page.click("button:has-text('Baidu') >> nth=0");
    await page.waitForTimeout(1800);
    const detailUrl = await page.url();
    await rec.log("open_provider_detail", `进入供应商详情页: ${detailUrl}`);

    const oneProvidersTypo = filteredText.trim() === "1 Providers";
    return {
      output: {
        total_providers_text: totalText,
        filtered_count_text: filteredText,
        provider_detail_url: detailUrl,
      },
      ux_signals: { has_one_providers_typo: oneProvidersTypo },
      ux_evidence: {
        has_one_providers_typo: oneProvidersTypo
          ? `单数结果文案显示 "${filteredText}"，且目录路径 /providers 与详情路径 ${detailUrl} 单复数不一致`
          : "",
      },
    };
  },

  async L09_model_detail_header_and_sidebar(page, rec) {
    await safeGoto(page,"https://infron.ai/models/z-ai/glm-5.2");
    await page.waitForTimeout(2500);
    await rec.log("goto", "打开 https://infron.ai/models/z-ai/glm-5.2");

    await page.evaluate(() => {
      const clipboard = navigator.clipboard;
      if (!clipboard?.writeText) throw new Error('剪贴板接口不可用');
      const write = clipboard.writeText;
      window.__restoreModelProbe = () => { clipboard.writeText = write; delete window.__copiedModelId; delete window.__restoreModelProbe; };
      window.__copiedModelId = null;
      clipboard.writeText = async function(text) {
        await write.call(clipboard,text);
        window.__copiedModelId = String(text);
      };
    });
    let copiedId;
    try {
      await page.click("css=button[aria-label='Copy model name']");
      await page.waitForFunction(()=>window.__copiedModelId!==null,undefined,{timeout:3000});
      copiedId = await page.evaluate(() => window.__copiedModelId);
    } finally {
      await page.evaluate(() => window.__restoreModelProbe?.());
    }
    await rec.log("copy_model_id", `剪贴板捕获复制文本: ${copiedId}`);

    const scrollBefore = await page.evaluate(() => window.scrollY);
    await page.click("button:text-is('Quick Start')");
    await page.waitForTimeout(800);
    const scrollAfter = await page.evaluate(() => window.scrollY);
    await rec.log("jump_quickstart", `点击 Quick Start 滚动偏移: ${scrollBefore}px -> ${scrollAfter}px`);

    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(300);
    await page.click("button:text-is('View More')");
    await page.waitForTimeout(1800);
    const familyUrl = await page.url();
    await rec.log("open_model_family", `点击 View More 跳转模型家族页 -> ${familyUrl}`);

    return {
      output: {
        copied_model_id: copiedId,
        quickstart_scrolled: scrollAfter > scrollBefore + 100,
        family_page_url: familyUrl,
      },
      ux_signals: {},
      ux_evidence: {},
    };
  },

  async L10_service_tier_pricing_and_telemetry(page, rec) {
    await safeGoto(page,"https://infron.ai/models/z-ai/glm-5.2");
    await page.waitForTimeout(2500);

    await page.click("css=button[aria-label='Select Standard tier']");
    await page.waitForTimeout(800);
    const readCount = () => {
      const m = document.body.innerText.match(/(\d+)\s+available providers?\b/i);
      return m ? Number(m[1]) : null;
    };
    const standard = await page.evaluate(readCount);
    if (!standard) throw new Error("Standard 可用数量未读到");
    await rec.log("inspect_standard", "Standard 可用数量 "+standard);
    await page.click("css=button[aria-label='Select Flex tier']");
    await page.waitForTimeout(900);
    const flex = await page.evaluate(readCount);
    const rows = await page.evaluate(() => {
      const table = [...document.querySelectorAll("table,[role=table]")].find(t=>
        /\binput\b/i.test(t.innerText) && /\boutput\b/i.test(t.innerText) && t.getClientRects().length);
      if (!table) {
        // Some renderings expose complete labelled rows rather than a table.
        return document.body.innerText.split(/\n/).filter(t=>/\binput\s*\$/i.test(t)&&/\boutput\s*\$/i.test(t))
          .slice(0,2).map(raw=>({raw}));
      }
      const headers = [...table.querySelectorAll('th,[role=columnheader]')].map(n=>n.innerText.trim());
      const at = re=>headers.findIndex(h=>re.test(h));
      const line = [...table.querySelectorAll('tbody tr,[role=row]')].filter(r=>
        r.querySelector('td,[role=cell]') && r.getClientRects().length).slice(0,2);
      line[0]?.scrollIntoView({block:'center'});
      return line.map(r=>{
        const cells = [...r.querySelectorAll('td,[role=cell]')];
        const cell = re=>cells[at(re)]?.innerText.trim();
        const current = re=>{
          const n = cells[at(re)]?.cloneNode(true);
          n?.querySelectorAll('s,del,.line-through,[style*="line-through"]').forEach(x=>x.remove());
          const values = (n?.textContent||'').match(/\$\s*\d+(?:\.\d+)?/g);
          return values?.length===1 ? values[0].replace(/\s/g,'') : null;
        };
        const raw = r.innerText.trim().replace(/\s+/g,' ');
        const name = (cell(/provider|name/i) || cells[0].innerText).split('\n')[0].replace(/\d+(?:\.\d+)?%\s*off/i,'').trim();
        const discount = raw.match(/(\d+(?:\.\d+)?)%\s*off/i)?.[1] || "0";
        const input = current(/\binput\b/i), output = current(/\boutput\b/i);
        const perf=[cell(/ttft|latency/i),cell(/throughput/i)];
        return {raw,name,discount,input,output,perf};
      });
    });
    if (!flex || rows.length < 2) throw new Error("未读到 Flex 提供方数量和前两行价格");
    const formatted = rows.map(r=>{
      if (!r.name) return r.raw;
      if (!r.input || !r.output) throw new Error("无法确认折后价格列");
      return `${r.name} (${r.discount}% off, Input ${r.input}/M, Output ${r.output}/M)`;
    });
    const prices = formatted.map(t=>t.match(/(\d+(?:\.\d+)?)%\s*off,?\s*Input\s*\$([\d.]+)/i));
    const paradox = prices.every(Boolean) && (+prices[0][1]-prices[1][1])*(+prices[0][2]-prices[1][2])>0;
    const measured = rows.every(r=>r.perf?.every(p=>!!p));
    const missing = measured && rows.every(r=>r.perf.every(p=>/^[-—]$|no data/i.test(p)));
    await rec.log("inspect_flex", "Flex 可用数量 "+flex+" · "+formatted.join(" | "));
    return {
      output:{standard_provider_count:standard, flex_provider_count:flex,
        flex_rank1_provider:formatted[0], flex_rank2_provider:formatted[1]},
      pricing_snapshot:{standard,flex,rows},
      ux_signals:{higher_discount_is_more_expensive:paradox,
        ...(measured ? {flex_missing_latency_throughput:missing} : {})},
      ux_evidence:{higher_discount_is_more_expensive:formatted.join(' / '),
        flex_missing_latency_throughput:JSON.stringify(rows.map(r=>r.perf))},
    };
  },

  async L11_provider_compliance_drawers(page, rec) {
    await safeGoto(page,"https://infron.ai/models/z-ai/glm-5.2");
    await page.waitForTimeout(2500);
    await page.click("css=button[aria-label='Select Standard tier']");
    await page.waitForTimeout(700);

    const overviewMax = await page.evaluate(() => {
      const m = document.body.innerText.match(/Max output[\s\n]+([0-9,K.]+\s*(?:tokens)?)/i);
      return m ? m[1].trim() : "";
    });
    await rec.log("read_overview_spec", `概览页 Max output=${overviewMax}`);

    const summaries = {};
    let hasHowToUse = true;
    for (const name of ["Alibaba Cloud Int.(SG)", "Tencent Cloud", "Z.ai"]) {
      await page.click(`text="${name}" >> nth=0`);
      await page.waitForTimeout(900);
      const info = await page.evaluate(() => {
        const dlg = [...document.querySelectorAll("[role=dialog]")].map(d => d.innerText.trim().replace(/\s+/g, " ")).find(t => t.includes("Provider Details")) || "";
        const maxOut = dlg.match(/Max Output\s+([0-9.]+K)/i)?.[1] || "";
        const retention = dlg.match(/Data Retention\s+([A-Za-z0-9 -]+?)(?:\s+Official|\s*$)/i)?.[1]?.trim() || "";
        const howTab = [...document.querySelectorAll("[role=dialog] button, [role=dialog] [role=tab]")].some(b => /How to use/i.test(b.innerText));
        const byok=dlg.match(/\bBYOK\s+([\w-]+)/i)?.[1] || '未展示';
        if (!maxOut || !retention) throw new Error('合规抽屉缺少 Max Output 或 Data Retention');
        return { summary: `Max Output=${maxOut}, Data Retention=${retention}, BYOK=${byok}`, maxOut, retention, howTab };
      });
      hasHowToUse &&= info.howTab;
      if (info.howTab) {
        await page.click("text=\"How to use\" >> nth=-1");
        await page.waitForFunction(()=>[...document.querySelectorAll('[role=dialog] [aria-selected=true],[role=dialog] [data-state=active]')].some(n=>/how to use/i.test(n.innerText)),undefined,{timeout:3000});
      }
      summaries[name] = info;
      await rec.log("inspect_drawer", `${name} -> ${info.summary}`);
      await page.keyboard.press("Escape");
      await page.waitForSelector("[role=dialog]",{state:"hidden",timeout:3000});
    }

    const splitMax = Object.values(summaries).some(v=>v.maxOut!==overviewMax);
    const nonZeroRetention = Object.values(summaries).some(s => s.retention && !/^zero retention$/i.test(s.retention));
    return {
      output: {
        overview_max_output: overviewMax,
        sg_ali_drawer: summaries["Alibaba Cloud Int.(SG)"]?.summary || "",
        tencent_drawer: summaries["Tencent Cloud"]?.summary || "",
        zai_drawer: summaries["Z.ai"]?.summary || "",
        drawer_has_how_to_use_tab: hasHowToUse,
      },
      ux_signals: {
        max_output_mismatch_128k_vs_131k: splitMax,
        retention_conflict_detected: nonZeroRetention,
      },
      ux_evidence: {
        max_output_mismatch_128k_vs_131k: splitMax
          ? `概览 Max output="${overviewMax}" vs SG 抽屉 "${summaries["Alibaba Cloud Int.(SG)"].summary}"`
          : "",
        retention_conflict_detected: nonZeroRetention
          ? Object.entries(summaries).map(([k, v]) => `${k}: ${v.retention}`).join(" | ")
          : "",
      },
    };
  },

  async L12_quickstart_and_api_reference_linkage(page, rec) {
    await safeGoto(page,"https://infron.ai/models/z-ai/glm-5.2");
    await page.waitForTimeout(2500);

    await page.click("css=button[aria-label='Select Standard tier']");
    await page.waitForTimeout(600);
    const stdCode = await page.evaluate(() =>
      [...document.querySelectorAll("pre,code")].map(c => c.innerText).find(t => t.includes("service_tier")) || ""
    );
    const stdTier = stdCode.match(/"service_tier":\s*"([a-z]+)"/i)?.[1] || "";
    await rec.log("check_std_quickstart", `Standard 档位代码 service_tier="${stdTier}"`);

    await page.click("css=button[aria-label='Select Flex tier']");
    await page.waitForTimeout(700);
    const flexCode = await page.evaluate(() =>
      [...document.querySelectorAll("pre,code")].map(c => c.innerText).find(t => t.includes("service_tier")) || ""
    );
    const flexTier = flexCode.match(/"service_tier":\s*"([a-z]+)"/i)?.[1] || "";
    await rec.log("check_flex_quickstart", `切换 Flex 后代码实时更新 service_tier="${flexTier}"`);

    const langs = [];
    for (const lang of ["Python", "TypeScript", "cURL"]) {
      await page.click(`loc=role:tab[name='${lang}']`);
      langs.push(lang);
      await page.waitForTimeout(350);
    }
    await rec.log("switch_code_tabs", `切换代码标签: ${langs.join(", ")}`);

    await page.click("loc=role:tab[name='API Reference']");
    await page.waitForTimeout(2000);
    const apiRefUrl = await page.url();
    const apiRefFacts = await page.evaluate(() => {
      const text = document.body.innerText;
      return {
        hasBalance: text.includes("api.onerouter.pro/v1/balance") || text.includes("/v1/balance"),
        mentionsUsageInclude: text.includes("usage") && text.includes("include"),
      };
    });
    await rec.log("switch_api_reference", `切换 API Reference -> ${apiRefUrl}`);

    const infHost = stdCode.match(/https:\/\/([a-z0-9.-]+)/i)?.[1] || "";
    const omitsUsage = !stdCode.includes("usage") && apiRefFacts.mentionsUsageInclude;
    return {
      output: {
        standard_code_tier: stdTier,
        flex_code_tier: flexTier,
        quickstart_languages: langs,
        api_ref_url: apiRefUrl,
        inference_host: infHost,
        balance_endpoint_present: apiRefFacts.hasBalance,
      },
      ux_signals: { quickstart_omits_usage_include: omitsUsage },
      ux_evidence: {
        quickstart_omits_usage_include: omitsUsage
          ? `站点域名 infron.ai vs 推理域名 ${infHost} vs 账单域名 api.onerouter.pro；且 Quick Start 默认代码未包含 usage.include=true`
          : "",
      },
    };
  },

  async L13_prism_i18n_auth_ui_and_guest_entry(page, rec) {
    await safeGoto(page,"https://infron.ai/playground");
    await page.waitForTimeout(2200);
    await rec.log("goto", "打开 https://infron.ai/playground (Infron Prism)");

    const needGuest = await page.evaluate(() =>
      [...document.querySelectorAll("button")].some(b => b.innerText.includes("Continue as guest") && b.offsetHeight > 0)
    );
    if (needGuest) {
      await page.click("button:has-text('Continue as guest')");
      await page.waitForTimeout(1600);
      await rec.log("click_continue_guest", "点击 Continue as guest 进入免密访客工作台");
    }

    const langCount = await page.evaluate(() => {
      const sel = [...document.querySelectorAll("select")].find(s => [...s.options].some(o => o.value === "zh-CN"));
      if (sel) sel.setAttribute("data-test-lang", "1");
      return sel ? sel.options.length : 0;
    });
    await page.selectOption("css=select[data-test-lang='1']", "zh-CN");
    await page.waitForTimeout(700);
    const zhSample = await page.evaluate(() =>
      [...document.querySelectorAll("h1,h2,h3,button")].map(e => e.innerText.trim()).find(t => /[\u4e00-\u9fa5]{2,}/.test(t)) || ""
    );
    await rec.log("switch_locale_zh", `共 ${langCount} 种语言，切换 zh-CN 示例文案="${zhSample}"`);

    await page.selectOption("css=select[data-test-lang='1']", "en");
    await page.waitForTimeout(700);
    const enState = await page.evaluate(() => ({
      restoredEn: [...document.querySelectorAll("button")].some(b => b.innerText.includes("Model catalog")) &&
                  [...document.querySelectorAll("button")].some(b => b.innerText.includes("Chat")),
      entered: [...document.querySelectorAll("button")].some(b => b.innerText.toLowerCase().includes("guest")) ||
               [...document.querySelectorAll("h1,h2,h3")].some(h => h.innerText.includes("Routing settings")),
      dupHeading: [...document.querySelectorAll("h1,h2,h3")].map(h => h.innerText.trim()).find(t => /behind the reply\..*behind the reply\./i.test(t)) || "",
    }));
    await rec.log("restore_locale_en", `切回 English 恢复英文导航=${enState.restoredEn}`);

    return {
      output: {
        supported_language_count: langCount,
        zh_localized_sample: zhSample,
        restored_en_ok: enState.restoredEn,
        guest_workspace_entered: enState.entered,
      },
      ux_signals: { has_duplicated_heading_span: Boolean(enState.dupHeading) },
      ux_evidence: {
        has_duplicated_heading_span: enState.dupHeading ? `标题元素 innerText="${enState.dupHeading}"` : "",
      },
    };
  },

  async L14_prism_routing_settings_and_reset(page, rec) {
    await safeGoto(page,"https://infron.ai/playground");
    await page.waitForTimeout(2000);
    await page.evaluate(() => {
      const sel = [...document.querySelectorAll("select")].find(s => [...s.options].some(o => o.value === "en"));
      if (sel && sel.value !== "en") {
        sel.value = "en";
        sel.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });
    await page.waitForTimeout(400);
    const needGuest = await page.evaluate(() =>
      [...document.querySelectorAll("button")].some(b => b.innerText.includes("Continue as guest") && b.offsetHeight > 0)
    );
    if (needGuest) {
      await page.click("button:has-text('Continue as guest')");
      await page.waitForTimeout(1600);
    }
    await page.click("loc=role:button[name='Chat']");
    await page.waitForTimeout(400);
    await page.click("button:text-is('Reset')");
    await page.waitForTimeout(400);
    await rec.log("open_prism_guest", "进入 Prism 英文态访客路由配置面板并初始化默认状态");

    const settings = () => {
      const buttons=[...document.querySelectorAll('button')];
      const choices = buttons.filter(b=>['Balanced','Low latency','Low cost'].includes(b.innerText.trim()));
      const active = choices.find(b=>b.getAttribute('aria-pressed')==='true' || b.getAttribute('aria-selected')==='true' ||
        ['active','checked','on'].includes(b.dataset.state) || /\b(active|selected|is-active)\b/.test(b.className));
      const inputs=[...document.querySelectorAll('input[type=number],input[type=range]')];
      const locate = re => inputs.find(n=>re.test([n.name,n.id,n.getAttribute('aria-label'),n.labels?.[0]?.innerText,n.parentElement?.innerText].join(' ')));
      const budget=locate(/budget/i) || inputs.find(n=>n.type==='number');
      const temp=locate(/temperature/i) || inputs.find(n=>n.type==='range');
      const toggle=buttons.find(b=>/collapse|expand|toggle/i.test(b.getAttribute('aria-label')||b.title||'') &&
        /rout|settings|panel/i.test(b.getAttribute('aria-label')||b.title||'')) ||
        buttons.find(b=>b.hasAttribute('aria-expanded')&&/routing settings/i.test(b.innerText));
      if (budget) budget.dataset.probe='budget';
      if (temp && temp!==budget) temp.dataset.probe='temp';
      if (toggle) toggle.dataset.probe='toggle';
      return {strategies:choices.map(b=>b.innerText.trim()),active:active?.innerText.trim(),
        budget:budget?.value,temperature:temp?.value,shown:!!budget?.getClientRects().length};
    };
    const initial = await page.evaluate(settings);
    if (!initial.shown || !initial.active || !initial.budget || !initial.temperature)
      throw new Error("未确认预算、温度及选中策略");
    for (const name of ["Balanced","Low latency","Low cost"]) {
      await page.click(`loc=role:button[name='${name}']`);
      const selected = await page.evaluate(settings);
      if (selected.active!==name) throw new Error("路由策略未生效 "+name);
      await rec.log("switch_routing_strategy", name);
    }
    await page.fill("css=input[data-probe=budget]",Number(initial.budget)===0.5?"0.3":"0.5");
    const changed = await page.evaluate(settings);
    const key = await page.evaluate(()=>document.querySelector('[data-probe=temp]').type==='range'?'ArrowLeft':'ArrowDown');
    await page.press("css=input[data-probe=temp]", Number(changed.temperature)>0?key:key==='ArrowLeft'?'ArrowRight':'ArrowUp');
    const modified = await page.evaluate(settings);
    const different=Number(initial.budget)!==Number(modified.budget);
    const tempChanged=Number(initial.temperature)!==Number(modified.temperature);
    await rec.log("modify_budget", `预算 ${initial.budget} → ${modified.budget}，温度 ${initial.temperature} → ${modified.temperature}`);
    await page.click("css=button[data-probe=toggle]");
    await page.waitForFunction(()=>!document.querySelector('[data-probe=budget]')?.getClientRects().length,undefined,{timeout:3000});
    await page.evaluate(settings);
    await page.click("css=button[data-probe=toggle]");
    await page.waitForFunction(()=>document.querySelector('input[type=number]')?.getClientRects().length>0,undefined,{timeout:3000});
    const reopened = await page.evaluate(settings);
    await rec.log("toggle_panel","折叠并重新展开路由配置");
    await page.click("button:text-is('Reset')");
    const restored = await page.evaluate(settings);
    await rec.log("reset_routing_settings", `恢复预算 ${restored.budget}，策略 ${restored.active}，温度 ${restored.temperature}`);
    return { output:{
      routing_strategies:initial.strategies, default_budget_usd:initial.budget, modified_budget_usd:modified.budget,
      strategies_activated:true, panel_collapsed_and_reopened:reopened.shown && reopened.budget===modified.budget,
      temperature_changed_and_reset:tempChanged && restored.temperature===initial.temperature,
      reset_restored_default:different && restored.budget===initial.budget && restored.active===initial.active
    }};
  },

  async L15_prism_intents_catalog_and_experiments(page, rec) {
    await safeGoto(page,"https://infron.ai/playground");
    await page.waitForTimeout(2000);
    await page.evaluate(() => {
      const sel = [...document.querySelectorAll("select")].find(s => [...s.options].some(o => o.value === "en"));
      if (sel && sel.value !== "en") {
        sel.value = "en";
        sel.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });
    await page.waitForTimeout(400);
    const needGuest = await page.evaluate(() =>
      [...document.querySelectorAll("button")].some(b => b.innerText.includes("Continue as guest") && b.offsetHeight > 0)
    );
    if (needGuest) {
      await page.click("button:has-text('Continue as guest')");
      await page.waitForTimeout(1600);
    }

    const navSections = await page.evaluate(() =>
      ["Chat", "History", "Model catalog", "Experiments"].filter(label =>
        [...document.querySelectorAll("button")].some(b => b.innerText.includes(label))
      )
    );
    await rec.log("inspect_prism_nav", `顶栏主导航: ${navSections.join(", ")}`);

    await page.click("button:has-text('Intents & agents')");
    await page.waitForTimeout(700);
    const routingLibOk = await page.evaluate(() => Boolean(document.querySelector("input[aria-label='Search routing library']")));
    if (routingLibOk) {
      await page.fill("css=input[aria-label='Search routing library']", "code");
      await page.waitForTimeout(400);
    }
    await rec.log("open_routing_library", `打开 25 intents · 25 agents 路由库=${routingLibOk}`);
    await page.keyboard.press("Escape");
    await page.waitForTimeout(450);

    await page.click("button:has-text('Model catalog') >> nth=0");
    await page.waitForTimeout(800);
    const catalogSearchOk = await page.evaluate(() => Boolean(document.querySelector("input[placeholder='Search by model name or ID']")));
    if (catalogSearchOk) {
      await page.fill("css=input[placeholder='Search by model name or ID']", "glm");
      await page.waitForTimeout(500);
    }
    await rec.log("inspect_prism_catalog", `切换 Model catalog 并搜索 glm, 搜索框可用=${catalogSearchOk}`);

    await page.click("button:has-text('Experiments') >> nth=0");
    await page.waitForTimeout(800);
    const expSubmodules = await page.evaluate(() =>
      ["Model comparison", "Prompt library", "Batch evaluations", "Tool tests"].filter(t =>
        document.body.innerText.includes(t)
      )
    );
    await rec.log("inspect_prism_experiments", `切换 Experiments 面板: ${expSubmodules.join(", ")}`);
    await page.click("loc=role:button[name='Quick guide']");
    await page.waitForFunction(()=>[...document.querySelectorAll("dialog[open],[role=dialog],[role=tooltip]")].some(n=>n.offsetHeight>0 && n.innerText.trim()),undefined,{timeout:3500});
    await rec.log("quick_guide", "打开引导面板");

    return {
      output: {
        main_nav_sections: navSections,
        routing_library_opened: routingLibOk,
        catalog_search_input_found: catalogSearchOk,
        experiment_submodules: expSubmodules,
        guide_opened: true,
      },
      ux_signals: {},
      ux_evidence: {},
    };
  },

  async L16_docs_global_search_and_navigation(page, rec) {
    await safeGoto(page,"https://infron.ai/docs");
    await page.waitForTimeout(2200);
    await rec.log("goto", "打开 https://infron.ai/docs 文档中心");

    await page.click("css=input[name='search-input']");
    await page.waitForTimeout(800);
    const emptyDialogText = await page.evaluate(() => {
      const dlg = document.querySelector("[role=dialog]");
      return dlg ? dlg.innerText.trim().replace(/\s+/g, " ").slice(0, 140) : "";
    });
    await rec.log("open_search_modal", `空查询弹窗初始文本: "${emptyDialogText}"`);

    await page.fill("css=[role=dialog] input[placeholder='Ask or search…']", "provider routing");
    await page.waitForTimeout(1400);
    const targetSel = "css=[role=dialog] a[href*='inference-provider-routing']";
    await page.waitForSelector(targetSel,{timeout:5000});
    const target = await page.evaluate(()=>{
      const a = document.querySelector("[role=dialog] a[href*='inference-provider-routing']");
      return a?.href;
    });
    const dest = new URL(target,"https://infron.ai");
    if (dest.origin !== "https://infron.ai" || !dest.pathname.endsWith("/inference-provider-routing"))
      throw new Error("未命中路由文档链接");
    await rec.log("search_docs_query", "搜索结果链接 "+dest.pathname);
    await page.click(targetSel+" >> nth=0");
    await page.waitForFunction(p=>location.pathname===p && document.querySelector("h1")?.innerText.trim(),dest.pathname,{timeout:8000});
    const targetUrl = await page.url();
    const heading = await page.evaluate(() => document.querySelector("h1")?.innerText?.trim() || "");
    await rec.log("open_routing_doc", `进入路由文档 ${targetUrl} -> H1="${heading}"`);

    const showsLiteralError = /\berror\b/i.test(emptyDialogText);
    return {
      output: {
        empty_dialog_raw_text: emptyDialogText,
        search_matched_routing: new URL(targetUrl).pathname===dest.pathname,
        target_doc_url: targetUrl,
        target_doc_heading: heading,
      },
      ux_signals: { empty_dialog_shows_literal_error: showsLiteralError },
      ux_evidence: {
        empty_dialog_shows_literal_error: showsLiteralError
          ? `/docs 搜索弹窗空查询状态 DOM 渲染原文: "${emptyDialogText}"`
          : "",
      },
    };
  },

  async L17_docs_six_sections_and_llms_txt(page, rec) {
    await safeGoto(page,"https://infron.ai/docs");
    await page.waitForTimeout(2000);

    const llmsHref = await page.evaluate(() =>
      document.querySelector("a[href*='llms']")?.getAttribute("href") || ""
    );
    await rec.log("check_llms_txt", `顶栏 LLMs.txt href="${llmsHref}"`);

    const visited = [];
    let billingTitle = "";
    const sectionSlugs = [
      ["LLM APIs", "/docs/llm-apis"],
      ["Media APIs", "/docs/media-apis"],
      ["Search APIs", "/docs/search-apis"],
      ["Billing APIs", "/docs/billing-apis"],
      ["Models & Providers APIs", "/docs/models-and-providers-apis"],
    ];
    for (const [label, slug] of sectionSlugs) {
      await page.click(`css=a[aria-label="${label}"]`);
      await page.waitForFunction(
        expected => location.pathname.startsWith(expected),
        slug,
        { timeout: 12000 }
      );
      await page.waitForTimeout(400);
      const u = await page.url();
      const t = await page.title();
      visited.push(u);
      if (label === "Billing APIs") billingTitle = t;
      await rec.log("switch_doc_section", `${label} -> ${u} (${t})`);
    }

    const leaksGitbook = llmsHref.includes("gitbook.io");
    return {
      output: {
        visited_sections: visited,
        billing_api_title: billingTitle,
        llms_txt_href: llmsHref,
      },
      ux_signals: { leaks_gitbook_domain: leaksGitbook },
      ux_evidence: {
        leaks_gitbook_domain: leaksGitbook ? `a[href*='llms'] 指向第三方域名: "${llmsHref}"` : "",
      },
    };
  },

  async L18_auth_redirect_continuity(page, rec) {
    const targets = [
      ["model_detail_redirect", "https://infron.ai/models/z-ai/glm-5.2"],
      ["collections_redirect", "https://infron.ai/collections/discounted-models"],
      ["providers_redirect", "https://infron.ai/providers"],
    ];
    const out = {};
    for (const [key, url] of targets) {
      await safeGoto(page,url);
      await page.waitForSelector("css=a[href^='/login']", { timeout: 12000 });
      await page.waitForTimeout(500);
      const href = await page.evaluate(() =>
        document.querySelector("a[href^='/login']")?.getAttribute("href") || ""
      );
      const redirectParam = href ? (new URL(href, "https://infron.ai").searchParams.get("redirect") || "") : "";
      out[key] = redirectParam;
      await rec.log("inspect_login_href", `${url} -> Login href="${href}" (redirect=${redirectParam})`);
    }

    return {
      output: out,
      ux_signals: {},
      ux_evidence: {},
    };
  },

  async L19_video_model_detail_adaptation(page, rec) {
    await safeGoto(page,"https://infron.ai/models?tab=video");
    await page.waitForTimeout(2400);
    const firstHeading = await page.evaluate(() => document.querySelector("h3")?.innerText?.trim() || "");
    await rec.log("goto_video_tab", `/models?tab=video 首张视频模型卡片="${firstHeading}"`);

    await page.click("css=h3 >> nth=0");
    await page.waitForTimeout(2300);
    if ((await page.url()).includes("tab=video")) {
      await page.click("button:text-is('View It') >> nth=0");
      await page.waitForTimeout(2200);
    }
    const videoUrl = await page.url();
    const details = await page.evaluate(() => {
      const title = document.querySelector("h1")?.innerText?.trim() || document.title;
      const text = document.body.innerText;
      const priceMatch = text.match(/\$[0-9.]+\s*\/\s*[A-Za-z0-9 ]+/);
      const hasApiRef = [...document.querySelectorAll("[role=tab],a")].some(e => /API Reference/i.test(e.innerText));
      const emptyTokenFields = /Context[\s\n]+(?:-|—|0)/i.test(text) || /1M tokens/i.test(text);
      return {
        title,
        pricing: priceMatch ? priceMatch[0].trim() : "",
        hasApiRef,
        emptyTokenFields,
      };
    });
    await rec.log("inspect_video_detail", `${videoUrl} -> title="${details.title}", pricing="${details.pricing}"`);

    return {
      output: {
        video_model_url: videoUrl,
        video_model_title: details.title,
        pricing_summary: details.pricing,
        has_api_reference_tab: details.hasApiRef,
      },
      ux_signals: { shows_empty_token_metrics_on_video: details.emptyTokenFields },
      ux_evidence: {
        shows_empty_token_metrics_on_video: details.emptyTokenFields
          ? `视频模型页 ${videoUrl} 仍沿用通用 LLM 指标槽位`
          : "",
      },
    };
  },

  async L20_mobile_viewport_responsive_and_drawer(page, rec) {
    {
      await safeGoto(page,"https://infron.ai/models");
      await page.waitForTimeout(2200);
      const modelsOverflow = await page.evaluate(() =>
        Math.max(0, Math.round(document.documentElement.scrollWidth - window.innerWidth))
      );
      await rec.log("check_mobile_models", `390×844 下 /models 横向溢出=${modelsOverflow}px`);

      await safeGoto(page,"https://infron.ai/models/z-ai/glm-5.2");
      await page.waitForTimeout(2400);
      const detailMetrics = await page.evaluate(() => ({
        vw: Math.round(window.innerWidth),
        overflow: Math.max(0, Math.round(document.documentElement.scrollWidth - window.innerWidth)),
      }));
      await rec.log("check_mobile_detail", `390×844 下详情页视口=${detailMetrics.vw}px, 横向溢出=${detailMetrics.overflow}px`);

      await page.click("text=\"Alibaba Cloud Int.(SG)\" >> nth=0");
      await page.waitForTimeout(1000);
      const drawer = await page.evaluate(()=>{
        const d = [...document.querySelectorAll("[role=dialog]")].find(el=>el.innerText.includes("Provider Details") && el.getBoundingClientRect().width>0);
        if (!d) return null;
        const box=d.getBoundingClientRect();
        return Math.max(0, Math.ceil(Math.max(document.documentElement.scrollWidth-innerWidth,
          box.right-innerWidth,-box.left,d.scrollWidth-d.clientWidth)));
      });
      if (drawer===null) throw new Error("未打开移动端抽屉");
      await rec.log("mobile_drawer_open","抽屉展开时横向溢出 "+drawer+"px");
      await page.keyboard.press("Escape");
      await page.waitForSelector("[role=dialog]",{state:"hidden",timeout:3500});
      const closed = await page.evaluate(() =>
        ![...document.querySelectorAll("[role=dialog]")].some(d => d.innerText.includes("Provider Details") && d.getBoundingClientRect().width > 0)
      );
      await rec.log("mobile_drawer_cycle", `窄屏抽屉打开=${drawer!==null}, Escape 关闭=${closed}`);

      const hasOverflow = modelsOverflow > 4 || detailMetrics.overflow > 4 || drawer > 4;
      return {
        output: {
          viewport_width: detailMetrics.vw,
          models_page_overflow_px: modelsOverflow,
          detail_page_overflow_px: detailMetrics.overflow,
          drawer_overflow_px: drawer,
          mobile_drawer_opened_and_closed: closed,
        },
        ux_signals: { has_mobile_horizontal_overflow: hasOverflow },
        ux_evidence: {
          has_mobile_horizontal_overflow: hasOverflow
            ? `390px 视口横向溢出: /models=${modelsOverflow}px, /models/z-ai/glm-5.2=${detailMetrics.overflow}px, drawer=${drawer}px`
            : "",
        },
      };
    }
  },
};

export async function runLiveBatch(page, scenarios, outDir) {
  await mkdir(outDir,{recursive:true,mode:0o700});
  const results = [];
  for (const scenario of scenarios) {
    const sid=scenario.id;
    const mobile = sid==='L20';
    const shotPath = join(outDir, sid+'.jpg');
    let recording, capture, rec, payload, capture_error, stop=false;
    let start=Date.now();
    try {
      if (!/^L\d{2}$/.test(sid) || !PROBES[scenario.probe]) throw new Error('未知场景');
      await requireVisitor(page);
      // Blank the dedicated tab before recording. Never include the prior page.
      await page.goto('about:blank');
      if (mobile) await page.cdp('Emulation.setDeviceMetricsOverride',
        {width:390,height:844,deviceScaleFactor:2,mobile:true});
      recording=await recordTab(page,join(outDir,sid));
      start=recording.start;
      rec=makeRecorder(page,start);
      payload=await PROBES[scenario.probe](guarded(page,recording),rec);
      await guard(page);
    } catch(err) {
      const msg=String(err?.message||err).slice(0,300);
      stop=/PRIVATE_STOP|EGO_.*(?:CONTROL|HANDED)|captcha|challenge/i.test(msg);
      const blocked=stop || !recording || /net::ERR_|ERR_INTERNET_DISCONNECTED|ERR_TIMED_OUT|did not answer Input/i.test(msg);
      payload={blocked, output:{}, error: stop ? "验证或账号边界，停止采集" : msg};
      if (rec && !stop) await rec.log("error", msg);
    } finally {
      if (recording) {
        try { capture=await recording.finish(shotPath); }
        catch(err) {
          stop ||= /PRIVATE_STOP|CONTROL|captcha|challenge/i.test(String(err));
          capture_error="标签页录制未完整结束";
        }
      }
      if (mobile) await page.cdp('Emulation.clearDeviceMetricsOverride');
    }
    const end=capture?.end??Date.now();
    const record={scenario_id:sid, started_utc:new Date(start).toISOString(),
      ended_utc:new Date(end).toISOString(), elapsed_ms:end-start, steps:rec?.steps||[],
      capture,capture_error,...payload};
    if(stop) Object.assign(record,{steps:[],capture:null,blocked:true,output:{},
      ux_signals:{},ux_evidence:{},pricing_snapshot:null,error:"验证或账号边界，停止采集"});
    const path=join(outDir,sid+'.json');
    await writeFile(path+'.part',JSON.stringify(record),{mode:0o600});
    await rename(path+'.part',path);
    results.push(record);
    if (stop || !recording) break;
  }
  return results;
}
