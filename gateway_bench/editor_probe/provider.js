'use strict';
const vscode = require('vscode');
function activate(context) {
  const calls = [];
  const enabled = () => vscode.workspace.getConfiguration('journeybench').get('allowExternalFixture') === true;
  function register(vendor, id, title, external) {
    const model = {
      id, name: title, version:'1', family: 'journeybench-test',
      detail: external ? 'Optional lab model' : 'Local control',
      maxInputTokens:8192, maxOutputTokens:256,
      capabilities:{toolCalling:true, imageInput:false}
    };
    const provider = {
      async provideLanguageModelChatInformation() {
        return external && !enabled() ? [] : [model];
      },
      async provideLanguageModelChatResponse(chosen, messages, options, progress, token) {
        if (token.isCancellationRequested) throw new vscode.CancellationError();
        calls.push({vendor, id: chosen.id, inputCount:messages.length, allowed:!external || enabled()});
        if (chosen.id !== id || (external && !enabled())) throw new Error('Fixture denied a route');
        progress.report(new vscode.LanguageModelTextPart('ack:' + id));
      },
      async provideTokenCount(model, input) {
        return typeof input === 'string' ? Math.ceil(input.length/4) : input.content.length;
      }
    };
    context.subscriptions.push(vscode.lm.registerLanguageModelChatProvider(vendor, provider));
  }
  register('jb-native', 'jb-default', 'JourneyBench Default', false);
  register('jb-external','jb-extra', 'JourneyBench Optional', true);
  return {calls, enabled};
}
module.exports = {activate};
