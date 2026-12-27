"""Local-only negative cases. No external endpoint accepts the injected fault."""
from .protocol import require

# Status, diagnosis, failing request, targeted correction, expected action at the client.
CASES = {
 'F01':(401,'常驻进程使用旧版本','引用版本 1','重载至版本 2','停止并重载'),
 'F02':(403,'模型不在允许列表','受限模型','改用已获准模型','保留权限边界'),
 'F03':(404,'模型目录无此项','已下架标识','换成在售兼容型号','核对目录'),
 'F04':(400,'上游拒绝流式模式','stream = true','只关闭流式模式','调整参数'),
 'F05':(415,'媒体类型错误','text/plain','改用 application/json','修正提交格式'),
 'F06':(422,'第三个工具参数类型错误','tools[2].type 为数字','将类型改为字符串','定位字段'),
 'F07':(402,'项目额度耗尽','余额有余，项目限额为零','恢复隔离项目的可用额度','核对费用归属'),
 'F08':(402,'团队硬预算拦截','累计 10 / 10 美元','模拟下月额度重置','等待重置'),
 'F09':(429,'上游免费池限流','剩余等待 6 秒','推进时钟 6 秒，保持免费线路','按等待头恢复'),
 'F10':(429,'并发槽已占满','正在执行 2 / 2','只释放一个并发槽','等待空槽'),
 'F11':(413,'请求体过大','请求体 1025 字节','压至 1024 字节','缩小请求体'),
 'F12':(503,'上游暂不可用','健康检查失败','在本地模拟健康检查恢复','有限退避'),
 'F13':(200,'流内错误，缺少终止事件','仅收到首段','丢弃不完整片段后读取完整流','拒绝半段答案'),
 'F14':(200,'工具调用等待结果','正文为空，存在工具标识','补齐匹配的工具结果','执行只读工具'),
 'F15':(200,'内容策略拒绝','收到拒绝终态','核对策略来源并结束交付','不重发'),
 'F16':(504,'工具已生效，回执超时','已执行，响应未到','查询原操作状态，复用结果','按幂等号查询'),
 'F17':(200,'实际模型不符合约束','返回模型乙','锁定允许的版本甲','核对实际线路'),
 'F18':(200,'同一请求出现在两条费用行','重复编号，各 3 分','按编号去重并核查总额','单笔对账'),
}

def exercise(case):
    code,reason,bad,fix,decision=CASES[case]
    # Evidence is a simulated response body / timer / ledger, independent of HTTP success.
    i=int(case[1:])
    def simulate(corrected):
        version,model,stream,ctype,field,quota,spent,wait,active,size,healthy=(
            2,'甲',False,'application/json','function',1,0,0,1,1024,True)
        if not corrected:
            if i==1:version=1
            if i==2:model='禁用'
            if i==3:model='下架'
            if i==4:stream=True
            if i==5:ctype='text/plain'
            if i==6:field=7
            if i==7:quota=0
            if i==8:spent=10
            if i==9:wait=6
            if i==10:active=2
            if i==11:size+=1
            if i==12:healthy=False
        for condition,status in [(version<2,401),(model=='禁用',403),(model=='下架',404),
                (stream,400),(ctype!='application/json',415),(type(field)!=str,422),
                (quota<=0 or spent>=10,402),(wait>0 or active>=2,429),(size>1024,413),(not healthy,503)]:
            if condition:return {'http':status,'deliveries':0}
        if i==13:
            chunks=['首段','尾段','DONE'] if corrected else ['首段','error']
            return dict(http=200,events=chunks,deliveries=int(chunks[-1]=='DONE'))
        if i==14:
            tools=['stock'] if not corrected else []
            return dict(http=200,tools=tools,deliveries=int(not tools))
        if i==15:return dict(http=200,refusal=True,deliveries=0,retries=0)
        if i==16:return dict(http=200 if corrected else 504,toolWrites=1,deliveries=int(corrected))
        if i==17:
            actual='甲' if corrected else '乙'
            return dict(http=200,model=actual,deliveries=int(actual==model))
        if i==18:
            ledger=[('request',3)]*2
            cents=sum(dict(ledger).values()) if corrected else sum(n for _,n in ledger)
            return dict(http=200,cents=cents,deliveries=int(cents==3))
        return dict(http=200,deliveries=1)
    a,b=simulate(False),simulate(True)
    require(a['http']==code and a['deliveries']==0,'故障分支未命中')
    require(b['http']==200 and b['deliveries']==int(case!='F15'),'恢复分支不符')
    return dict(initial=a,after=b,input=bad,diagnosis=reason,action=decision,fix=fix)
