// Orca 채팅 탭 하나를 닫는다. 탭의 X 를 누른 것과 같다(대화 기록은 Session History 에 남는다).
// Orca CLI 에는 채팅을 닫는 명령이 없다(1.4.288 의 `orca chat` 은 rename 만 있다).
// 그래서 CLI 가 쓰는 런타임 클라이언트로 런타임 RPC `agentSession.close` 를 직접 부른다(Orca 1.4.284 에서 확인).
// 공개 명령이 아니므로 Orca 판이 바뀌면 깨질 수 있다. 깨지면 session.py 가 로그에 실패를 남기고 사람이 탭을 직접 닫는다.
//
// session.py(close_chat_when_idle)가 Orca 에 들어 있는 node 로 실행한다.
//   ORCA_CLI_JS_DIR=<Orca.app>/Contents/Resources/app.asar.unpacked/out/cli <node> chat-close.js <sessionId>
// 출력: JSON 한 줄. 종료 코드 0 = Orca 가 받아들였다 · 1 = 실패 · 2 = 인자가 틀렸다
'use strict';

const path = require('node:path');

const sessionId = process.argv[2];
const cliDir = process.env.ORCA_CLI_JS_DIR;

if (!sessionId || !cliDir) {
  console.log(JSON.stringify({ ok: false, error: 'usage: ORCA_CLI_JS_DIR=<out/cli> chat-close.js <sessionId>' }));
  process.exit(2);
}

(async () => {
  try {
    const { RuntimeClient } = require(path.join(cliDir, 'runtime', 'client.js'));
    const response = await new RuntimeClient().call('agentSession.close', { sessionId });
    const ok = response?.ok === true && response?.result?.ok === true;
    console.log(JSON.stringify({ ok, result: response?.result ?? null }));
    process.exit(ok ? 0 : 1);
  } catch (error) {
    console.log(JSON.stringify({ ok: false, code: error?.code ?? null, error: String(error?.message ?? error) }));
    process.exit(1);
  }
})();
