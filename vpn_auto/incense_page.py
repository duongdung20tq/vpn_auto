"""HTML of the 'thắp hương' page: inline CSS/JS only, so it works offline.

__IP__ is replaced with the machine being connected to. The page polls thap_huong_status.js
(written next to it by RDP Auto) to show the live connection state and celebrate when it gets in.
The lunar calendar block between the LUNAR markers is checked against known dates in the tests.
"""

PAGE = r'''<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Thắp hương cầu remote</title>
<style>
  :root {
    --wall-top: #2b0c0c;
    --wall-bottom: #120507;
    --lacquer: #6b1414;
    --lacquer-dark: #3d0909;
    --gold: #d9a441;
    --gold-light: #f3d27a;
    --text: #f6e7c9;
    --muted: #c9ae86;
    --panel: rgba(30, 8, 8, 0.72);
    --ember: #ff7a1f;
    --ok: #4ade80;
    --warn: #fbbf24;
    --bad: #f87171;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; }
  body {
    min-height: 100vh;
    overflow-x: hidden;
    background:
      radial-gradient(ellipse 60% 45% at 50% 38%, rgba(255, 170, 70, 0.16), transparent 70%),
      linear-gradient(var(--wall-top), var(--wall-bottom));
    color: var(--text);
    font: 16px/1.6 "Segoe UI", system-ui, sans-serif;
  }
  #ambient, #fx { position: fixed; inset: 0; width: 100%; height: 100%; pointer-events: none; }
  #ambient { z-index: 0; }
  #fx { z-index: 60; }
  .wrap { position: relative; z-index: 1; max-width: 780px; margin: 0 auto; padding: 26px 16px 40px; }
  header { text-align: center; }
  h1 {
    margin: 0;
    font: 700 34px/1.2 "Palatino Linotype", "Book Antiqua", Georgia, serif;
    color: var(--gold-light);
    letter-spacing: 0.5px;
    animation: titleglow 4s ease-in-out infinite;
  }
  @keyframes titleglow {
    0%, 100% { text-shadow: 0 2px 10px rgba(217, 164, 65, 0.3); }
    50% { text-shadow: 0 2px 22px rgba(255, 190, 90, 0.7); }
  }
  .sub { margin: 8px 0 0; color: var(--muted); }
  .sub b { color: var(--text); }
  .chips-row { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; margin-top: 12px; }
  .lunar, .live {
    display: inline-flex; align-items: center; gap: 8px; max-width: 100%;
    padding: 5px 14px; border-radius: 999px;
    border: 1px solid rgba(217, 164, 65, 0.45); background: var(--panel);
    font-size: 14px; color: var(--muted);
  }
  .lunar.special { color: var(--gold-light); border-color: var(--gold); animation: special 2.4s ease-in-out infinite; }
  @keyframes special { 50% { box-shadow: 0 0 16px rgba(243, 210, 122, 0.55); } }
  .live[hidden], .lunar[hidden] { display: none; }
  .live .dot { flex: none; width: 10px; height: 10px; border-radius: 50%; background: var(--muted); }
  .live.connecting .dot { background: var(--warn); animation: blink 1s ease-in-out infinite; }
  .live.connected .dot, .live.ready .dot { background: var(--ok); box-shadow: 0 0 10px var(--ok); }
  .live.error .dot { background: var(--bad); }
  .live #live-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 520px; color: var(--text); }
  .live #live-time { flex: none; opacity: 0.7; }
  @keyframes blink { 50% { opacity: 0.25; } }

  /* ---------- altar ---------- */
  .altar { position: relative; margin: 22px auto 0; max-width: 660px; }
  .altar.bow { animation: bow 0.9s ease-in-out 3; }
  @keyframes bow { 50% { transform: translateY(10px) scale(0.982); filter: brightness(0.85); } }
  .lantern {
    position: absolute; top: 6px; width: 46px; z-index: 3;
    transform-origin: 50% -34px;
    animation: swing 3.2s ease-in-out infinite alternate;
  }
  .lantern.left { left: 4px; }
  .lantern.right { right: 4px; animation-delay: -1.6s; }
  .lantern::before { content: ""; position: absolute; left: 22px; top: -34px; width: 2px; height: 34px; background: var(--gold); }
  .lantern .cap { width: 26px; height: 7px; margin: 0 auto; border-radius: 3px; background: var(--gold); }
  .lantern .lamp {
    width: 46px; height: 56px; border-radius: 50% / 45%;
    background:
      repeating-linear-gradient(90deg, transparent 0 8px, rgba(90, 10, 10, 0.35) 8px 9px),
      radial-gradient(ellipse at 50% 45%, #ffd27a 0, #e63b2e 48%, #8f1414 100%);
    animation: lampglow 2.4s ease-in-out infinite;
  }
  .lantern .tassel { width: 4px; height: 26px; margin: 0 auto; border-radius: 2px; background: linear-gradient(var(--gold), #b91c1c); }
  @keyframes swing { from { transform: rotate(-6deg); } to { transform: rotate(6deg); } }
  @keyframes lampglow {
    0%, 100% { box-shadow: 0 0 18px 4px rgba(255, 90, 40, 0.35); }
    50% { box-shadow: 0 0 30px 9px rgba(255, 120, 50, 0.55); }
  }
  .plaque {
    position: relative; overflow: hidden;
    margin: 0 auto 22px; width: max-content; max-width: calc(100% - 120px);
    padding: 10px 28px;
    border: 3px double var(--gold); border-radius: 6px;
    background: linear-gradient(var(--lacquer), var(--lacquer-dark));
    color: var(--gold-light);
    font: 700 24px/1.2 "Palatino Linotype", "Book Antiqua", Georgia, serif;
    letter-spacing: 6px; text-align: center;
    box-shadow: 0 6px 24px rgba(0, 0, 0, 0.45), inset 0 0 18px rgba(0, 0, 0, 0.35);
  }
  .plaque::after {
    content: ""; position: absolute; top: 0; bottom: 0; left: -60%; width: 40%;
    background: linear-gradient(100deg, transparent, rgba(255, 240, 200, 0.4), transparent);
    animation: sheen 5s ease-in-out infinite;
  }
  @keyframes sheen { 0%, 55% { left: -60%; } 100% { left: 130%; } }
  .scene {
    position: relative; z-index: 0;
    display: flex; align-items: flex-end; justify-content: space-between; gap: 10px;
    padding: 0 18px; height: 300px;
    transform-origin: bottom center;
  }
  .scene::before {
    content: ""; position: absolute; z-index: -1; left: 50%; top: 10px;
    width: 460px; height: 320px; margin-left: -230px;
    background: radial-gradient(ellipse, rgba(255, 170, 70, 0.25), transparent 68%);
    animation: halo 3.6s ease-in-out infinite;
    pointer-events: none;
  }
  @keyframes halo { 50% { opacity: 0.55; transform: scale(0.94); } }
  .table {
    height: 30px;
    border-top: 3px solid var(--gold); border-radius: 4px;
    background:
      repeating-linear-gradient(90deg, transparent 0 38px, rgba(217, 164, 65, 0.35) 38px 40px),
      linear-gradient(var(--lacquer), var(--lacquer-dark));
    box-shadow: 0 14px 30px rgba(0, 0, 0, 0.5);
  }

  /* candles */
  .candle { position: relative; display: flex; flex-direction: column; align-items: center; }
  .candle::before {
    content: ""; position: absolute; top: -40px; left: 50%;
    width: 120px; height: 120px; margin-left: -60px; border-radius: 50%;
    background: radial-gradient(circle, rgba(255, 190, 90, 0.38), transparent 65%);
    animation: candleglow 0.9s ease-in-out infinite alternate;
    pointer-events: none;
  }
  .candle.right::before { animation-duration: 1.15s; }
  @keyframes candleglow { from { opacity: 0.65; transform: scale(0.94); } to { opacity: 1; transform: scale(1.05); } }
  .flame {
    width: 14px; height: 28px;
    border-radius: 50% 50% 50% 50% / 60% 60% 40% 40%;
    background: radial-gradient(ellipse at 50% 72%, #fff8dc 0, #ffd166 35%, #ff8c1a 66%, rgba(255, 90, 0, 0) 76%);
    transform-origin: 50% 90%;
    animation: flicker 0.16s ease-in-out infinite alternate, sway 2.6s ease-in-out infinite;
  }
  .candle.right .flame { animation-duration: 0.21s, 3.1s; }
  @keyframes flicker {
    from { scale: 1 1; opacity: 0.95; }
    to { scale: 0.93 1.08; opacity: 1; }
  }
  @keyframes sway { 0%, 100% { rotate: -3deg; } 50% { rotate: 3deg; } }
  .wick { width: 2px; height: 6px; background: #2b1a10; }
  .wax { width: 24px; height: 118px; border-radius: 4px 4px 2px 2px; background: linear-gradient(90deg, #8f1515, #e0453a 40%, #9c1b1b); }
  .holder { width: 46px; height: 14px; border-radius: 50%; background: radial-gradient(ellipse at 50% 30%, var(--gold-light), #9a6a1c); }

  /* fruit tray */
  .fruit { position: relative; width: 130px; height: 96px; }
  .fruit .plate { position: absolute; left: 0; right: 0; bottom: 0; height: 20px; border-radius: 50%; background: radial-gradient(ellipse at 50% 30%, var(--gold-light), #9a6a1c); }
  .fruit .f { position: absolute; border-radius: 50%; box-shadow: inset -6px -6px 12px rgba(0, 0, 0, 0.3); transition: transform 0.3s; }
  .fruit:hover .f { transform: translateY(-4px); }
  .f1 { width: 56px; height: 56px; left: 37px; bottom: 30px; background: radial-gradient(circle at 35% 30%, #c7e57a, #4d7c0f); }
  .f2 { width: 38px; height: 38px; left: 8px; bottom: 12px; background: radial-gradient(circle at 35% 30%, #ffc56b, #e8590c); }
  .f3 { width: 38px; height: 38px; left: 84px; bottom: 12px; background: radial-gradient(circle at 35% 30%, #ff8a8a, #b91c1c); }
  .f4 { width: 30px; height: 30px; left: 50px; bottom: 10px; background: radial-gradient(circle at 35% 30%, #fff1a6, #d4a20b); }

  /* incense bowl + sticks */
  .censer { position: relative; width: 150px; height: 280px; }
  .bowl {
    position: absolute; left: 15px; bottom: 0; z-index: 2;
    width: 120px; height: 66px;
    border-radius: 14px 14px 60px 60px / 14px 14px 46px 46px;
    background: radial-gradient(ellipse at 50% 15%, var(--gold-light), #b8862e 55%, #6e4a14);
    box-shadow: 0 8px 18px rgba(0, 0, 0, 0.45);
  }
  .bowl::before {
    content: ""; position: absolute; top: -8px; left: 5px; right: 5px; height: 18px;
    border-radius: 50%;
    background: radial-gradient(ellipse, #e2d8c6, #a99a83);
    box-shadow: inset 0 2px 4px rgba(0, 0, 0, 0.3);
  }
  .bowl::after { content: "福"; position: absolute; left: 0; right: 0; top: 18px; text-align: center; color: #7a1010; font: 700 24px/1 serif; opacity: 0.8; }
  .ripple {
    position: absolute; left: 50%; bottom: 46px; z-index: 3;
    width: 60px; height: 20px; margin-left: -30px;
    border: 2px solid rgba(243, 210, 122, 0.8); border-radius: 50%;
    opacity: 0; pointer-events: none;
  }
  .ripple.go { animation: ripple 1.8s ease-out; }
  @keyframes ripple { from { opacity: 0.9; transform: scale(1); } to { opacity: 0; transform: scale(6); } }
  .sticks {
    position: absolute; left: 50%; bottom: 56px; z-index: 1;
    display: flex; gap: 16px; align-items: flex-end;
    transform: translateX(-50%);
  }
  .stick { display: flex; flex-direction: column; align-items: center; transform: rotate(var(--tilt, 0deg)); transform-origin: bottom center; }
  .stick .body { position: relative; width: 5px; height: 120px; border-radius: 2px 2px 0 0; background: linear-gradient(90deg, #6b4429, #9a6a45 50%, #6b4429); }
  .stick .stem { width: 3px; height: 54px; background: #c0392b; }
  .stick.burnt .body { background: #8d8478; }
  .tip { position: absolute; top: -3px; left: 50%; width: 7px; height: 7px; margin-left: -3.5px; border-radius: 50%; }
  .stick.lit .tip {
    background: radial-gradient(circle, #fff3c4 0, var(--ember) 45%, #b4380a 85%);
    box-shadow: 0 0 8px 3px rgba(255, 122, 31, 0.75);
    animation: glow 1.6s ease-in-out infinite;
  }
  .stick.flash .tip { animation: ignite 0.7s ease-out; }
  @keyframes glow { 50% { box-shadow: 0 0 13px 6px rgba(255, 122, 31, 0.95); } }
  @keyframes ignite {
    0% { transform: scale(3.4); box-shadow: 0 0 26px 12px rgba(255, 210, 90, 0.95); }
    100% { transform: scale(1); box-shadow: 0 0 8px 3px rgba(255, 122, 31, 0.75); }
  }
  .smoke { position: absolute; left: 50%; bottom: 4px; width: 0; height: 0; pointer-events: none; display: none; }
  .stick.lit .smoke { display: block; }
  .smoke i {
    position: absolute; left: -8px; bottom: 0; width: 16px; height: 16px; border-radius: 50%;
    background: radial-gradient(circle, rgba(236, 232, 226, 0.55), rgba(236, 232, 226, 0) 70%);
    opacity: 0;
    animation: riseL 5.2s ease-out infinite;
  }
  .smoke i:nth-child(even) { animation-name: riseR; }
  .smoke i:nth-child(2) { animation-delay: 1.05s; }
  .smoke i:nth-child(3) { animation-delay: 2.1s; }
  .smoke i:nth-child(4) { animation-delay: 3.15s; }
  .smoke i:nth-child(5) { animation-delay: 4.2s; }
  @keyframes riseL {
    0% { transform: translate(0, 0) scale(0.5); opacity: 0; }
    12% { opacity: 0.8; }
    35% { transform: translate(-10px, -60px) scale(1.5); }
    65% { transform: translate(12px, -120px) scale(2.6); opacity: 0.45; }
    100% { transform: translate(-16px, -190px) scale(3.8); opacity: 0; }
  }
  @keyframes riseR {
    0% { transform: translate(0, 0) scale(0.5); opacity: 0; }
    12% { opacity: 0.8; }
    35% { transform: translate(10px, -60px) scale(1.5); }
    65% { transform: translate(-12px, -120px) scale(2.6); opacity: 0.45; }
    100% { transform: translate(16px, -190px) scale(3.8); opacity: 0; }
  }
  .ash { position: absolute; z-index: 1; width: 3px; height: 3px; border-radius: 50%; background: #d6cdbf; animation: ashfall 1.5s ease-in forwards; pointer-events: none; }
  @keyframes ashfall { from { transform: translate(0, 0); opacity: 0.95; } to { transform: translate(var(--drift), var(--fall)); opacity: 0; } }

  /* water cups */
  .cups { display: flex; gap: 8px; padding-bottom: 2px; }
  .cup { position: relative; overflow: hidden; width: 20px; height: 16px; border-radius: 0 0 9px 9px; background: linear-gradient(#f8fafc, #c7cdd6); box-shadow: 0 3px 6px rgba(0, 0, 0, 0.35); }
  .cup::after {
    content: ""; position: absolute; top: 0; left: -120%; width: 60%; height: 100%;
    background: linear-gradient(100deg, transparent, rgba(255, 255, 255, 0.9), transparent);
    animation: sheen 4.5s ease-in-out infinite;
  }
  .cup:nth-child(2)::after { animation-delay: 0.4s; }
  .cup:nth-child(3)::after { animation-delay: 0.8s; }

  /* lower tier: wooden fish, offerings, coins */
  .tier { width: 86%; margin: 0 auto; }
  .tier-items { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; height: 92px; padding: 0 26px; }
  .table2 { height: 22px; }
  .mo-wrap { position: relative; width: 96px; height: 70px; display: flex; align-items: flex-end; justify-content: center; }
  .mo {
    position: relative; width: 84px; height: 54px; padding: 0; cursor: pointer;
    border: none; border-radius: 50% 50% 46% 46% / 62% 62% 38% 38%;
    background: radial-gradient(ellipse at 40% 28%, #d69a5c, #8a5220 62%, #4a2a0e);
    box-shadow: 0 6px 12px rgba(0, 0, 0, 0.45);
  }
  .mo::after { content: ""; position: absolute; left: 14px; right: 14px; top: 54%; height: 4px; border-radius: 2px; background: #2a1606; }
  .mo:focus-visible { outline: 2px solid var(--gold-light); outline-offset: 3px; }
  .mo.hit { animation: hit 0.16s ease-out; }
  @keyframes hit { 50% { transform: scale(0.92, 0.88) translateY(3px); } }
  .mallet {
    position: absolute; right: 0; bottom: 30px; width: 6px; height: 50px; border-radius: 3px;
    background: linear-gradient(90deg, #5a3410, #8a5a2a);
    transform-origin: 50% 100%; transform: rotate(30deg);
    pointer-events: none;
  }
  .mallet::before { content: ""; position: absolute; top: -9px; left: -5px; width: 16px; height: 14px; border-radius: 50%; background: radial-gradient(circle at 40% 35%, #b07a45, #5a3410); }
  .mallet.hit { animation: strike 0.18s ease-out; }
  @keyframes strike { 45% { transform: rotate(-14deg); } }
  .plus {
    position: absolute; left: 50%; bottom: 52px; white-space: nowrap;
    color: var(--gold-light); font-weight: 700; font-size: 15px;
    text-shadow: 0 0 8px rgba(255, 190, 90, 0.8);
    transform: translateX(-50%);
    animation: plus 1.1s ease-out forwards; pointer-events: none;
  }
  @keyframes plus {
    from { opacity: 0; transform: translate(-50%, 0) scale(0.7); }
    20% { opacity: 1; transform: translate(calc(-50% + var(--dx) * 0.3), -14px) scale(1.1); }
    to { opacity: 0; transform: translate(calc(-50% + var(--dx)), -62px) scale(1); }
  }
  .offerings { flex: 1; display: flex; flex-wrap: nowrap; justify-content: center; align-items: flex-end; gap: 4px; min-width: 0; padding-bottom: 2px; }
  .offer { display: inline-block; font-size: 30px; line-height: 1; filter: drop-shadow(0 3px 3px rgba(0, 0, 0, 0.45)); animation: drop 0.75s cubic-bezier(0.3, 1.6, 0.5, 1) both; }
  @keyframes drop { 0% { transform: translateY(-110px) scale(0.6) rotate(-20deg); opacity: 0; } 50% { opacity: 1; } 100% { transform: translateY(0) scale(1) rotate(0); } }
  .coins { display: flex; gap: 10px; padding-bottom: 4px; }
  .coin-wrap { perspective: 300px; }
  .coin-wrap.toss { animation: toss 1.2s cubic-bezier(0.3, 0.7, 0.4, 1); }
  @keyframes toss { 0% { transform: translateY(0); } 40% { transform: translateY(-80px); } 75% { transform: translateY(0); } 86% { transform: translateY(-9px); } 100% { transform: translateY(0); } }
  .coin { position: relative; width: 42px; height: 42px; transform-style: preserve-3d; transition: transform 1.2s cubic-bezier(0.15, 0.65, 0.25, 1); }
  .face { position: absolute; inset: 0; border-radius: 50%; backface-visibility: hidden; }
  .face::after { content: ""; position: absolute; left: 50%; top: 50%; width: 11px; height: 11px; margin: -5.5px 0 0 -5.5px; background: var(--lacquer-dark); box-shadow: 0 0 0 2px rgba(0, 0, 0, 0.25); }
  .yang { background: radial-gradient(circle at 35% 30%, #fff1b8, #d9a441 55%, #8a5a12); box-shadow: inset 0 0 0 3px #a8761d, 0 3px 6px rgba(0, 0, 0, 0.4); }
  .yin { background: radial-gradient(circle at 35% 30%, #c08457, #7a4a22 60%, #4a2b10); box-shadow: inset 0 0 0 3px #5b3514, 0 3px 6px rgba(0, 0, 0, 0.4); transform: rotateY(180deg); }
  .pray-hands {
    position: absolute; left: 50%; top: 38%; z-index: 5;
    font-size: 96px; line-height: 1;
    transform: translate(-50%, -50%) scale(0.6); opacity: 0; pointer-events: none;
    filter: drop-shadow(0 0 24px rgba(255, 200, 100, 0.8));
  }
  .pray-hands.go { animation: hands 2.7s ease-in-out; }
  @keyframes hands {
    0% { opacity: 0; transform: translate(-50%, -50%) scale(0.6); }
    12% { opacity: 1; transform: translate(-50%, -50%) scale(1); }
    30% { transform: translate(-50%, -40%) scale(0.92); }
    45% { transform: translate(-50%, -50%) scale(1); }
    63% { transform: translate(-50%, -40%) scale(0.92); }
    78% { transform: translate(-50%, -50%) scale(1); opacity: 1; }
    100% { opacity: 0; transform: translate(-50%, -55%) scale(1.1); }
  }

  /* ---------- controls + text ---------- */
  .status { min-height: 1.6em; margin: 18px 0 0; text-align: center; color: var(--gold-light); font-weight: 600; }
  .status.pop { animation: statuspop 0.4s ease-out; }
  @keyframes statuspop { from { transform: scale(0.94); opacity: 0.4; } to { transform: scale(1); opacity: 1; } }
  .fortune {
    margin: 12px auto 0; max-width: 520px; padding: 16px 20px;
    border: 1px solid var(--gold); border-radius: 10px;
    background: var(--panel); text-align: center;
    transform-origin: top center;
  }
  .fortune[hidden] { display: none; }
  .fortune.show { animation: flipin 0.6s cubic-bezier(0.3, 1.4, 0.5, 1); }
  @keyframes flipin { from { transform: perspective(600px) rotateX(-90deg); opacity: 0; } to { transform: perspective(600px) rotateX(0); opacity: 1; } }
  .fortune .name { font: 700 22px/1.3 "Palatino Linotype", "Book Antiqua", Georgia, serif; color: var(--gold-light); }
  .fortune .text { margin-top: 6px; }
  .rites {
    display: grid; gap: 12px; margin-top: 18px; padding: 16px 18px;
    border: 1px solid rgba(217, 164, 65, 0.35); border-radius: 12px; background: var(--panel);
  }
  .rite { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .rite .label { min-width: 96px; color: var(--muted); font-weight: 600; }
  button {
    padding: 9px 18px;
    border: 1px solid var(--gold); border-radius: 999px;
    background: linear-gradient(#8a1c1c, #5a0f0f);
    color: var(--gold-light); font: 600 15px/1.2 "Segoe UI", system-ui, sans-serif;
    cursor: pointer;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.35);
    transition: transform 0.12s, background 0.2s;
  }
  button:hover:not(:disabled) { background: linear-gradient(#a52626, #6b1212); transform: translateY(-1px); }
  button:active:not(:disabled) { transform: translateY(1px) scale(0.98); }
  button:focus-visible { outline: 2px solid var(--gold-light); outline-offset: 3px; }
  button:disabled { opacity: 0.5; cursor: default; }
  .chip { padding: 6px 13px; background: transparent; box-shadow: none; }
  .chip[aria-pressed="true"] { background: var(--gold); color: #3a0a0a; }
  .gift { padding: 7px 13px; }
  .merit { margin-left: 4px; color: var(--muted); }
  .merit b { color: var(--gold-light); font-size: 18px; display: inline-block; }
  .merit b.bump { animation: bump 0.25s ease-out; }
  @keyframes bump { 50% { transform: scale(1.35); } }
  .sound {
    position: fixed; top: 14px; right: 14px; z-index: 70;
    width: 44px; height: 44px; padding: 0; font-size: 20px; line-height: 1;
  }
  .prayer {
    margin: 22px 0 0; padding: 18px 22px;
    border-left: 3px solid var(--gold); border-radius: 0 10px 10px 0;
    background: var(--panel);
  }
  .prayer h2 { margin: 0 0 8px; font: 700 20px/1.3 "Palatino Linotype", "Book Antiqua", Georgia, serif; color: var(--gold-light); }
  .prayer p { margin: 0 0 8px; }
  footer { margin-top: 22px; text-align: center; color: var(--muted); font-size: 14px; }

  /* ---------- celebration ---------- */
  .celebrate {
    position: fixed; inset: 0; z-index: 50;
    display: grid; place-items: center; padding: 16px;
    background: radial-gradient(circle, rgba(70, 12, 12, 0.55), rgba(0, 0, 0, 0.78));
  }
  .celebrate[hidden] { display: none; }
  .celebrate .card {
    max-width: 460px; padding: 26px 28px; text-align: center;
    border: 2px solid var(--gold); border-radius: 16px;
    background: linear-gradient(var(--lacquer), var(--lacquer-dark));
    box-shadow: 0 0 60px rgba(255, 190, 90, 0.45);
  }
  .celebrate.show .card { animation: popin 0.7s cubic-bezier(0.3, 1.6, 0.5, 1); }
  @keyframes popin { from { transform: scale(0.4); opacity: 0; } to { transform: scale(1); opacity: 1; } }
  .celebrate .big { font-size: 54px; line-height: 1; animation: wiggle 0.8s ease-in-out infinite alternate; }
  @keyframes wiggle { from { transform: rotate(-10deg); } to { transform: rotate(10deg) scale(1.1); } }
  .celebrate h2 {
    margin: 10px 0 6px;
    font: 700 30px/1.2 "Palatino Linotype", "Book Antiqua", Georgia, serif;
    background: linear-gradient(90deg, var(--gold), #fff3c4, var(--gold));
    background-size: 200% 100%;
    -webkit-background-clip: text; background-clip: text; color: transparent;
    animation: shimmer 2s linear infinite;
  }
  @keyframes shimmer { to { background-position: -200% 0; } }
  .celebrate p { margin: 0 0 16px; }

  @media (max-width: 600px) {
    h1 { font-size: 27px; }
    .plaque { font-size: 18px; letter-spacing: 3px; padding: 8px 14px; }
    .lantern { display: none; }
    .scene { transform: scale(0.72); margin-top: -84px; padding: 0; }
    .fruit, .cups { display: none; }
    .tier { width: 100%; }
    .tier-items { padding: 0 6px; }
    .rite .label { min-width: 100%; }
  }
  button.pulse { animation: btnpulse 0.6s ease-out 2; }
  @keyframes btnpulse { 50% { box-shadow: 0 0 0 7px rgba(243, 210, 122, 0.4); } }
  @media (prefers-reduced-motion: reduce) {
    /* stop the decorative motion; the incense still burns down (that is a transition, kept) */
    *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; }
    .stick.lit .smoke i { opacity: 0.35; transform: translate(0, -40px) scale(1.6); }
  }
</style>
</head>
<body>
<canvas id="ambient" aria-hidden="true"></canvas>
<canvas id="fx" aria-hidden="true"></canvas>
<button class="sound" id="sound" type="button" aria-pressed="false" title="Bật/tắt âm thanh">🔊</button>

<main class="wrap">
  <header>
    <h1>Thắp hương cầu remote</h1>
    <p class="sub">RDP Auto đang thử vào <b id="ip">__IP__</b>. Trong lúc chờ, mời bạn thắp nén hương.</p>
    <div class="chips-row">
      <span class="lunar" id="lunar"></span>
      <span class="live" id="live" hidden><span class="dot"></span><span id="live-text"></span><span id="live-time"></span></span>
    </div>
  </header>

  <section class="altar" id="altar" aria-label="Bàn thờ">
    <div class="lantern left" aria-hidden="true"><div class="cap"></div><div class="lamp"></div><div class="cap"></div><div class="tassel"></div></div>
    <div class="lantern right" aria-hidden="true"><div class="cap"></div><div class="lamp"></div><div class="cap"></div><div class="tassel"></div></div>
    <div class="plaque">VẠN GÓI NHƯ Ý</div>
    <div class="scene">
      <div class="candle left"><div class="flame"></div><div class="wick"></div><div class="wax"></div><div class="holder"></div></div>
      <div class="fruit" aria-hidden="true"><div class="f f1"></div><div class="f f2"></div><div class="f f3"></div><div class="f f4"></div><div class="plate"></div></div>
      <div class="censer" id="censer">
        <div class="sticks" id="sticks"></div>
        <div class="bowl" id="bowl"></div>
        <div class="ripple"></div><div class="ripple"></div><div class="ripple"></div>
      </div>
      <div class="cups" aria-hidden="true"><div class="cup"></div><div class="cup"></div><div class="cup"></div></div>
      <div class="candle right"><div class="flame"></div><div class="wick"></div><div class="wax"></div><div class="holder"></div></div>
    </div>
    <div class="table"></div>
    <div class="tier">
      <div class="tier-items">
        <div class="mo-wrap" id="mo-wrap"><button class="mo" id="mo" type="button" aria-label="Gõ mõ"></button><div class="mallet" id="mallet"></div></div>
        <div class="offerings" id="offerings" aria-label="Lễ vật đã dâng"></div>
        <div class="coins" aria-hidden="true">
          <div class="coin-wrap"><div class="coin" id="coin1"><div class="face yang"></div><div class="face yin"></div></div></div>
          <div class="coin-wrap"><div class="coin" id="coin2"><div class="face yang"></div><div class="face yin"></div></div></div>
        </div>
      </div>
      <div class="table table2"></div>
    </div>
    <div class="pray-hands" id="hands" aria-hidden="true">🙏</div>
  </section>

  <p class="status" id="status" aria-live="polite"></p>
  <div class="fortune" id="fortune" hidden aria-live="polite">
    <div class="name" id="fortune-name"></div>
    <div class="text" id="fortune-text"></div>
  </div>

  <section class="rites" aria-label="Hành lễ">
    <div class="rite">
      <span class="label">Dâng hương</span>
      <span class="chip-group" role="group" aria-label="Số nén hương">
        <button class="chip" type="button" data-n="1" aria-pressed="false">1 nén</button>
        <button class="chip" type="button" data-n="3" aria-pressed="true">3 nén</button>
        <button class="chip" type="button" data-n="5" aria-pressed="false">5 nén</button>
      </span>
      <button id="light" type="button">Thắp 3 nén hương</button>
      <button id="bow" type="button" disabled>Vái 3 vái</button>
    </div>
    <div class="rite">
      <span class="label">Xin lộc</span>
      <button id="ask" type="button">Xin quẻ</button>
      <button id="toss" type="button">Gieo âm dương</button>
    </div>
    <div class="rite">
      <span class="label">Tích đức</span>
      <button id="knock" type="button">Gõ mõ</button>
      <button id="auto" type="button" aria-pressed="false">Tự gõ: tắt</button>
      <span class="merit">Công đức: <b id="merit">0</b></span>
    </div>
    <div class="rite">
      <span class="label">Dâng lễ</span>
      <span id="gifts" class="rite"></span>
    </div>
  </section>

  <section class="prayer">
    <h2>Văn khấn</h2>
    <p>Con kính lạy các cụ.</p>
    <p>Hôm nay, <span id="today"></span>, con thành tâm thắp nén hương thơm, kính xin các cụ chứng giám.</p>
    <p>Con đang remote vào máy <b>__IP__</b>. Mạng thì chập chờn, gói tin rơi như lá mùa thu. Cúi xin các cụ phù hộ độ trì cho đường truyền thông suốt, lần kết nối tới là vào thẳng desktop, phiên làm việc không rớt giữa chừng, token không đòi PIN lại.</p>
    <p>Con xin đa tạ các cụ!</p>
  </section>

  <footer>
    <div id="totals"></div>
    <div>Phím Space: gõ mõ. Trang chạy offline trên máy này, không gửi dữ liệu đi đâu.</div>
  </footer>
</main>

<div class="celebrate" id="celebrate" hidden role="dialog" aria-modal="true" aria-labelledby="celebrate-title">
  <div class="card">
    <div class="big">🎉</div>
    <h2 id="celebrate-title">Các cụ đã phù hộ!</h2>
    <p id="celebrate-text"></p>
    <button id="celebrate-close" type="button">Đa tạ các cụ</button>
  </div>
</div>

<script>
/*LUNAR-START*/
// Vietnamese lunar calendar (UTC+7), after Ho Ngoc Duc's published algorithm.
function jdFromDate(dd, mm, yy) {
  var a = Math.floor((14 - mm) / 12), y = yy + 4800 - a, m = mm + 12 * a - 3;
  var jd = dd + Math.floor((153 * m + 2) / 5) + 365 * y + Math.floor(y / 4) - Math.floor(y / 100) + Math.floor(y / 400) - 32045;
  if (jd < 2299161) jd = dd + Math.floor((153 * m + 2) / 5) + 365 * y + Math.floor(y / 4) - 32083;
  return jd;
}
function newMoonDay(k, tz) {
  var T = k / 1236.85, T2 = T * T, T3 = T2 * T, dr = Math.PI / 180;
  var jd1 = 2415020.75933 + 29.53058868 * k + 0.0001178 * T2 - 0.000000155 * T3;
  jd1 += 0.00033 * Math.sin((166.56 + 132.87 * T - 0.009173 * T2) * dr);
  var M = 359.2242 + 29.10535608 * k - 0.0000333 * T2 - 0.00000347 * T3;
  var Mpr = 306.0253 + 385.81691806 * k + 0.0107306 * T2 + 0.00001236 * T3;
  var F = 21.2964 + 390.67050646 * k - 0.0016528 * T2 - 0.00000239 * T3;
  var C1 = (0.1734 - 0.000393 * T) * Math.sin(M * dr) + 0.0021 * Math.sin(2 * dr * M);
  C1 = C1 - 0.4068 * Math.sin(Mpr * dr) + 0.0161 * Math.sin(dr * 2 * Mpr);
  C1 = C1 - 0.0004 * Math.sin(dr * 3 * Mpr);
  C1 = C1 + 0.0104 * Math.sin(dr * 2 * F) - 0.0051 * Math.sin(dr * (M + Mpr));
  C1 = C1 - 0.0074 * Math.sin(dr * (M - Mpr)) + 0.0004 * Math.sin(dr * (2 * F + M));
  C1 = C1 - 0.0004 * Math.sin(dr * (2 * F - M)) - 0.0006 * Math.sin(dr * (2 * F + Mpr));
  C1 = C1 + 0.0010 * Math.sin(dr * (2 * F - Mpr)) + 0.0005 * Math.sin(dr * (2 * Mpr + M));
  var deltat = T < -11
    ? 0.001 + 0.000839 * T + 0.0002261 * T2 - 0.00000845 * T3 - 0.000000081 * T * T3
    : -0.000278 + 0.000265 * T + 0.000262 * T2;
  return Math.floor(jd1 + C1 - deltat + 0.5 + tz / 24);
}
function sunLongitude(jdn, tz) {
  var T = (jdn - 2451545.5 - tz / 24) / 36525, T2 = T * T, dr = Math.PI / 180;
  var M = 357.52910 + 35999.05030 * T - 0.0001559 * T2 - 0.00000048 * T * T2;
  var L0 = 280.46645 + 36000.76983 * T + 0.0003032 * T2;
  var DL = (1.914600 - 0.004817 * T - 0.000014 * T2) * Math.sin(dr * M);
  DL += (0.019993 - 0.000101 * T) * Math.sin(dr * 2 * M) + 0.000290 * Math.sin(dr * 3 * M);
  var L = (L0 + DL) * dr;
  L -= Math.PI * 2 * Math.floor(L / (Math.PI * 2));
  return Math.floor(L / Math.PI * 6);
}
function lunarMonth11(yy, tz) {
  var k = Math.floor((jdFromDate(31, 12, yy) - 2415021) / 29.530588853);
  var nm = newMoonDay(k, tz);
  return sunLongitude(nm, tz) >= 9 ? newMoonDay(k - 1, tz) : nm;
}
function leapMonthOffset(a11, tz) {
  var k = Math.floor((a11 - 2415021.076998695) / 29.530588853 + 0.5), last, i = 1;
  var arc = sunLongitude(newMoonDay(k + i, tz), tz);
  do { last = arc; i++; arc = sunLongitude(newMoonDay(k + i, tz), tz); } while (arc !== last && i < 14);
  return i - 1;
}
function solarToLunar(dd, mm, yy) {
  var tz = 7, day = jdFromDate(dd, mm, yy);
  var k = Math.floor((day - 2415021.076998695) / 29.530588853);
  var start = newMoonDay(k + 1, tz);
  if (start > day) start = newMoonDay(k, tz);
  var a11 = lunarMonth11(yy, tz), b11 = a11, year;
  if (a11 >= start) { year = yy; a11 = lunarMonth11(yy - 1, tz); }
  else { year = yy + 1; b11 = lunarMonth11(yy + 1, tz); }
  var diff = Math.floor((start - a11) / 29), leap = false, month = diff + 11;
  if (b11 - a11 > 365) {
    var leapDiff = leapMonthOffset(a11, tz);
    if (diff >= leapDiff) { month = diff + 10; leap = diff === leapDiff; }
  }
  if (month > 12) month -= 12;
  if (month >= 11 && diff < 4) year -= 1;
  return { day: day - start + 1, month: month, year: year, leap: leap };
}
function canChiYear(y) {
  var CAN = ["Giáp", "Ất", "Bính", "Đinh", "Mậu", "Kỷ", "Canh", "Tân", "Nhâm", "Quý"];
  var CHI = ["Tý", "Sửu", "Dần", "Mão", "Thìn", "Tỵ", "Ngọ", "Mùi", "Thân", "Dậu", "Tuất", "Hợi"];
  return CAN[(y + 6) % 10] + " " + CHI[(y + 8) % 12];
}
/*LUNAR-END*/
(function () {
  "use strict";
  var BURN_SECONDS = 180;
  var STORE_KEY = "thap-huong";
  var STATUS_FILE = "thap_huong_status.js";
  var reduceMotion = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var $ = function (id) { return document.getElementById(id); };
  var IP = $("ip").textContent;

  var FORTUNES = [
    ["Thượng thượng cát", "Lần kết nối tới là vào thẳng desktop."],
    ["Đại cát", "Gói tin thông suốt, ping xanh như lá."],
    ["Trung cát", "Vào được, nhưng nhớ lưu file thường xuyên."],
    ["Cát", "Kiên nhẫn thêm vài lần nữa, các cụ đang xếp hàng gói tin cho con."],
    ["Tiểu cát", "VPN vững như kiềng ba chân, miễn là token còn cắm."],
    ["Bình", "Mạng đang chập chờn. Uống chén trà rồi quay lại."],
    ["Hạ", "Các cụ bảo: kiểm tra lại mật khẩu xem nào."]
  ];
  var GIFTS = [
    ["🍜", "Mì tôm", "Đã dâng gói mì tôm. Các cụ ăn tạm, phù hộ con vào nhanh."],
    ["☕", "Cà phê", "Đã dâng ly cà phê sữa đá. Các cụ tỉnh táo canh gói tin giúp con."],
    ["🍊", "Đĩa cam", "Đã dâng đĩa cam. Mong đường truyền ngọt như cam."],
    ["🧧", "Phong bao", "Đã dâng phong bao. Các cụ nhận lộc, phù hộ không rớt mạng."],
    ["🔑", "Token dự phòng", "Đã dâng token dự phòng. Các cụ giữ giúp, đừng để hỏi PIN lại."],
    ["🔌", "Cáp mạng", "Đã dâng sợi cáp mạng mới. Các cụ thay giúp đoạn cáp lỏng."]
  ];
  var LIVE = {
    idle: "RDP Auto sẵn sàng", connecting: "Đang kết nối", connected: "Đã vào desktop",
    ready: "Đã tới màn hình đăng nhập", stopped: "Đã dừng", error: "Lỗi"
  };

  /* ---------- saved counters (this browser only) ---------- */
  var stats = { sticks: 0, merit: 0, granted: 0, muted: false };
  try { Object.assign(stats, JSON.parse(localStorage.getItem(STORE_KEY) || "{}")); } catch (e) { /* keep defaults */ }
  function save() { try { localStorage.setItem(STORE_KEY, JSON.stringify(stats)); } catch (e) { /* storage blocked */ } }
  function showTotals() {
    $("totals").textContent = "Đã thắp " + stats.sticks + " nén hương · Cầu được ước thấy " + stats.granted + " lần";
    $("merit").textContent = stats.merit;
  }
  showTotals();

  var statusEl = $("status");
  function say(text) {
    statusEl.textContent = text;
    statusEl.classList.remove("pop"); void statusEl.offsetWidth; statusEl.classList.add("pop");
  }
  function replay(el, cls) { el.classList.remove(cls); void el.offsetWidth; el.classList.add(cls); }

  /* ---------- sound: synthesized with WebAudio, nothing is downloaded ---------- */
  var audio = null;
  function ac() {
    if (stats.muted) return null;
    if (!audio) {
      try { audio = new (window.AudioContext || window.webkitAudioContext)(); } catch (e) { return null; }
    }
    if (audio.state === "suspended") audio.resume();
    return audio;
  }
  function tone(freq, delay, dur, peak, type) {
    var a = ac(); if (!a) return;
    var t = a.currentTime + delay, o = a.createOscillator(), g = a.createGain();
    o.type = type || "sine";
    o.frequency.setValueAtTime(freq, t);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(peak, t + 0.008);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(g); g.connect(a.destination);
    o.start(t); o.stop(t + dur + 0.05);
  }
  function soundBell() {
    [[196, 4.2, 0.26], [392, 3.2, 0.13], [541, 2.6, 0.09], [1058, 1.8, 0.05], [1750, 1.2, 0.035]]
      .forEach(function (p) { tone(p[0], 0, p[1], p[2]); });
  }
  function soundKnock() {
    var a = ac(); if (!a) return;
    var t = a.currentTime, o = a.createOscillator(), g = a.createGain();
    o.type = "triangle";
    o.frequency.setValueAtTime(900, t);
    o.frequency.exponentialRampToValueAtTime(380, t + 0.07);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.6, t + 0.003);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.14);
    o.connect(g); g.connect(a.destination);
    o.start(t); o.stop(t + 0.16);
  }
  function soundClink() { tone(2400, 0, 0.25, 0.07); tone(3150, 0.06, 0.22, 0.05); }
  function soundChime() { tone(880, 0, 0.7, 0.07); tone(1320, 0.09, 0.6, 0.05); }
  function soundCrackle(count) {
    var a = ac(); if (!a) return;
    var len = Math.floor(a.sampleRate * 0.05), buf = a.createBuffer(1, len, a.sampleRate), d = buf.getChannelData(0);
    for (var i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 3);
    for (var k = 0; k < count; k++) {
      var src = a.createBufferSource(), g = a.createGain();
      src.buffer = buf; g.gain.value = 0.2 + Math.random() * 0.35;
      src.connect(g); g.connect(a.destination);
      src.start(a.currentTime + k * 0.07 + Math.random() * 0.05);
    }
  }
  var soundBtn = $("sound");
  function showSound() {
    soundBtn.textContent = stats.muted ? "🔇" : "🔊";
    soundBtn.setAttribute("aria-pressed", String(stats.muted));
    soundBtn.title = stats.muted ? "Bật âm thanh" : "Tắt âm thanh";
  }
  soundBtn.addEventListener("click", function () { stats.muted = !stats.muted; save(); showSound(); if (!stats.muted) soundChime(); });
  showSound();

  /* ---------- solar + lunar date ---------- */
  var now = new Date();
  var lunar = solarToLunar(now.getDate(), now.getMonth() + 1, now.getFullYear());
  var lunarText = "ngày " + lunar.day + " tháng " + lunar.month + (lunar.leap ? " nhuận" : "") + " năm " + canChiYear(lunar.year);
  $("today").textContent = "ngày " + now.getDate() + " tháng " + (now.getMonth() + 1) + " năm " + now.getFullYear() +
    " (tức " + lunarText + " âm lịch)";
  var lunarEl = $("lunar");
  if (lunar.day === 1) {
    lunarEl.textContent = "✨ Hôm nay mùng 1 tháng " + lunar.month + " âm lịch - thắp hương linh nghiệm gấp đôi";
    lunarEl.classList.add("special");
  } else if (lunar.day === 15) {
    lunarEl.textContent = "✨ Hôm nay ngày rằm tháng " + lunar.month + " âm lịch - các cụ nghe rõ hơn mọi ngày";
    lunarEl.classList.add("special");
  } else {
    lunarEl.textContent = "Âm lịch: " + lunarText;
  }

  /* ---------- ambient sparks rising over the page ---------- */
  var amb = $("ambient"), actx = amb.getContext("2d"), sparks = [], dpr = Math.min(window.devicePixelRatio || 1, 2);
  function sizeCanvas(c, cx) {
    c.width = Math.floor(innerWidth * dpr); c.height = Math.floor(innerHeight * dpr);
    cx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  function newSpark(anywhere) {
    return {
      x: Math.random() * innerWidth, y: anywhere ? Math.random() * innerHeight : innerHeight + 10,
      r: 0.6 + Math.random() * 1.7, vy: 0.25 + Math.random() * 0.6,
      ph: Math.random() * 6.28, sw: 0.3 + Math.random() * 0.8, hue: 26 + Math.random() * 22, life: 0.4 + Math.random() * 0.6
    };
  }
  sizeCanvas(amb, actx);
  for (var s = 0; s < 55; s++) sparks.push(newSpark(true));
  function ambientFrame(t) {
    actx.clearRect(0, 0, innerWidth, innerHeight);
    actx.globalCompositeOperation = "lighter";
    for (var i = 0; i < sparks.length; i++) {
      var p = sparks[i];
      p.y -= p.vy; p.ph += 0.02; p.x += Math.sin(p.ph) * p.sw * 0.5;
      if (p.y < -12) { sparks[i] = newSpark(false); continue; }
      var flick = 0.5 + 0.5 * Math.sin(t / 280 + p.ph * 3);
      actx.globalAlpha = p.life * (0.3 + 0.7 * flick) * Math.min(1, p.y / 180);
      var grd = actx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.r * 4);
      grd.addColorStop(0, "hsla(" + p.hue + ",100%,72%,1)");
      grd.addColorStop(1, "hsla(" + p.hue + ",100%,50%,0)");
      actx.fillStyle = grd;
      actx.beginPath(); actx.arc(p.x, p.y, p.r * 4, 0, 6.283); actx.fill();
    }
    actx.globalAlpha = 1;
    requestAnimationFrame(ambientFrame);
  }
  if (!reduceMotion) requestAnimationFrame(ambientFrame);

  /* ---------- incense sticks ---------- */
  var sticksEl = $("sticks"), censer = $("censer"), bowl = $("bowl");
  var sticks = [], count = 3, lit = false, burnTimer = null, ashTimer = null;
  var lightBtn = $("light"), bowBtn = $("bow");
  var chips = Array.prototype.slice.call(document.querySelectorAll(".chip"));

  function buildSticks(n) {
    sticksEl.innerHTML = "";
    sticksEl.style.gap = (n >= 5 ? 11 : 16) + "px";
    sticks = [];
    for (var i = 0; i < n; i++) {
      var tilt = n === 1 ? 0 : -11 + 22 * i / (n - 1);
      var el = document.createElement("div");
      el.className = "stick";
      el.style.setProperty("--tilt", tilt.toFixed(1) + "deg");
      el.innerHTML = '<div class="body"><div class="tip"><div class="smoke"><i></i><i></i><i></i><i></i><i></i></div></div></div><div class="stem"></div>';
      sticksEl.appendChild(el);
      sticks.push(el);
    }
  }
  function setCount(n) {
    count = n;
    chips.forEach(function (c) { c.setAttribute("aria-pressed", String(Number(c.dataset.n) === n)); });
    lightBtn.textContent = "Thắp " + n + " nén hương";
    buildSticks(n);
  }
  chips.forEach(function (c) { c.addEventListener("click", function () { if (!lit) setCount(Number(c.dataset.n)); }); });
  setCount(3);

  function ripple() {
    Array.prototype.forEach.call(document.querySelectorAll(".ripple"), function (r, i) {
      setTimeout(function () { replay(r, "go"); }, i * 300);
    });
  }
  function dropAsh() {
    if (!lit || reduceMotion) return;
    var litSticks = sticks.filter(function (el) { return el.classList.contains("lit"); });
    if (!litSticks.length) return;
    var tip = litSticks[Math.floor(Math.random() * litSticks.length)].querySelector(".tip").getBoundingClientRect();
    var box = censer.getBoundingClientRect(), bowlTop = bowl.getBoundingClientRect().top;
    var a = document.createElement("span");
    a.className = "ash";
    a.style.left = (tip.left + tip.width / 2 - box.left - 1.5) + "px";
    a.style.top = (tip.top - box.top) + "px";
    a.style.setProperty("--fall", Math.max(10, bowlTop - tip.top + 6) + "px");
    a.style.setProperty("--drift", (Math.random() * 12 - 6) + "px");
    censer.appendChild(a);
    setTimeout(function () { a.remove(); }, 1600);
  }
  function burnOut() {
    lit = false;
    clearInterval(ashTimer);
    sticks.forEach(function (el) { el.classList.remove("lit"); el.classList.add("burnt"); });
    lightBtn.disabled = false;
    lightBtn.textContent = "Thắp " + count + " nén hương";
    chips.forEach(function (c) { c.disabled = false; });
    bowBtn.disabled = true;
    say("Hương đã tàn. Các cụ đã nhận lời.");
  }
  lightBtn.addEventListener("click", function () {
    lit = true;
    clearTimeout(burnTimer);
    sticks.forEach(function (el, i) {
      var body = el.querySelector(".body");
      el.classList.remove("burnt", "lit");
      body.style.transition = "none";
      body.style.height = "120px";
      void body.offsetHeight;
      setTimeout(function () {  // the sticks catch fire one after another
        if (!lit) return;
        el.classList.add("lit", "flash");
        setTimeout(function () { el.classList.remove("flash"); }, 700);
        body.style.transition = "height " + BURN_SECONDS + "s linear";
        body.style.height = "8px";
      }, 300 * i);
    });
    burnTimer = setTimeout(burnOut, BURN_SECONDS * 1000 + 300 * sticks.length);
    clearInterval(ashTimer);
    ashTimer = setInterval(dropAsh, 850);
    ripple();
    soundBell();
    stats.sticks += count; save(); showTotals();
    lightBtn.disabled = true;
    lightBtn.textContent = "Hương đang cháy...";
    chips.forEach(function (c) { c.disabled = true; });
    bowBtn.disabled = false;
    say("Hương đã thắp. Mời bạn vái 3 vái.");
  });

  /* ---------- bow ---------- */
  var altar = $("altar"), hands = $("hands");
  bowBtn.addEventListener("click", function () {
    replay(altar, "bow");
    replay(hands, "go");
    tone(330, 0, 0.6, 0.05); tone(330, 0.9, 0.6, 0.05); tone(330, 1.8, 0.8, 0.05);
    say("Đã vái 3 vái. Tâm thành ắt kết nối 🙏");
  });

  /* ---------- fortune slip + yin-yang coins ---------- */
  var fortune = $("fortune");
  function showFortune(name, text) {
    $("fortune-name").textContent = name;
    $("fortune-text").textContent = text;
    fortune.hidden = false;
    replay(fortune, "show");
  }
  function needIncense() {
    if (lit) return false;
    say("Thắp hương trước đã rồi hãy xin lộc.");
    replay(lightBtn, "pulse");
    return true;
  }
  $("ask").addEventListener("click", function () {
    if (needIncense()) return;
    var pick = FORTUNES[Math.floor(Math.random() * FORTUNES.length)];
    soundChime();
    showFortune("Quẻ " + pick[0], pick[1]);
  });
  var coins = [$("coin1"), $("coin2")], coinTurn = [0, 0], tossing = false;
  $("toss").addEventListener("click", function () {
    if (needIncense() || tossing) return;
    tossing = true;
    var yang = [Math.random() < 0.5, Math.random() < 0.5];
    coins.forEach(function (c, i) {
      replay(c.parentNode, "toss");
      coinTurn[i] = (Math.floor(coinTurn[i] / 360) + 5 + i) * 360 + (yang[i] ? 0 : 180);
      c.style.transform = "rotateY(" + coinTurn[i] + "deg)";
    });
    setTimeout(soundClink, 900);
    setTimeout(function () {
      tossing = false;
      if (yang[0] !== yang[1]) showFortune("Âm dương", "Một sấp một ngửa: các cụ đồng ý! Lần kết nối tới sẽ vào được.");
      else if (yang[0]) showFortune("Hai mặt ngửa", "Các cụ cười. Gieo lại xem nào.");
      else showFortune("Hai mặt sấp", "Các cụ chưa đồng ý. Thắp thêm nén hương nữa đi.");
    }, 1250);
  });

  /* ---------- wooden fish: merit +1 ---------- */
  var mo = $("mo"), moWrap = $("mo-wrap"), mallet = $("mallet"), meritEl = $("merit"), autoTimer = null;
  function knock() {
    stats.merit += 1; save();
    meritEl.textContent = stats.merit;
    replay(meritEl, "bump");
    replay(mo, "hit");
    replay(mallet, "hit");
    var p = document.createElement("span");
    p.className = "plus";
    p.textContent = "+1 công đức";
    p.style.setProperty("--dx", (Math.random() * 40 - 20) + "px");
    moWrap.appendChild(p);
    setTimeout(function () { p.remove(); }, 1150);
    soundKnock();
  }
  mo.addEventListener("click", knock);
  $("knock").addEventListener("click", knock);
  var autoBtn = $("auto");
  autoBtn.addEventListener("click", function () {
    if (autoTimer) { clearInterval(autoTimer); autoTimer = null; }
    else { knock(); autoTimer = setInterval(knock, 800); }
    autoBtn.setAttribute("aria-pressed", String(!!autoTimer));
    autoBtn.textContent = autoTimer ? "Tự gõ: bật" : "Tự gõ: tắt";
  });
  document.addEventListener("keydown", function (e) {
    if (e.code === "Space" && e.target === document.body) { e.preventDefault(); knock(); }
  });

  /* ---------- offerings ---------- */
  var offerings = $("offerings"), giftsEl = $("gifts");
  GIFTS.forEach(function (g) {
    var b = document.createElement("button");
    b.type = "button"; b.className = "gift";
    b.textContent = g[0] + " " + g[1];
    b.addEventListener("click", function () {
      var o = document.createElement("span");
      o.className = "offer"; o.textContent = g[0]; o.title = g[1];
      offerings.appendChild(o);
      while (offerings.children.length > 7) offerings.removeChild(offerings.firstChild);
      soundChime();
      say(g[2]);
    });
    giftsEl.appendChild(b);
  });

  /* ---------- fireworks + falling petals ---------- */
  var fx = $("fx"), fctx = fx.getContext("2d"), fxRunning = false, particles = [], petals = [], fxEnd = 0, nextBurst = 0;
  var COLORS = ["#ffd166", "#ff6b6b", "#f3d27a", "#ff9f1c", "#ffe8a3", "#ef476f", "#7ee787"];
  function burst() {
    var x = innerWidth * (0.12 + Math.random() * 0.76), y = innerHeight * (0.12 + Math.random() * 0.35);
    var col = COLORS[Math.floor(Math.random() * COLORS.length)];
    for (var i = 0; i < 80; i++) {
      var a = Math.random() * Math.PI * 2, sp = 1.2 + Math.random() * 4.8;
      particles.push({ x: x, y: y, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp, life: 1, col: col });
    }
    soundCrackle(6);
  }
  function petal() {
    return {
      x: Math.random() * innerWidth, y: -20 - Math.random() * 200,
      vy: 0.7 + Math.random() * 1.3, ph: Math.random() * 6.28, rot: Math.random() * 6.28, vr: (Math.random() - 0.5) * 0.06,
      size: 5 + Math.random() * 5, col: Math.random() < 0.6 ? "#ffd84d" : "#ff9fb8"
    };
  }
  function fxFrame(t) {
    fctx.clearRect(0, 0, innerWidth, innerHeight);
    if (t < fxEnd && t > nextBurst) { burst(); nextBurst = t + 380 + Math.random() * 420; }
    fctx.globalCompositeOperation = "lighter";
    for (var i = particles.length - 1; i >= 0; i--) {
      var p = particles[i];
      p.vx *= 0.985; p.vy = p.vy * 0.985 + 0.045; p.x += p.vx; p.y += p.vy; p.life -= 0.011;
      if (p.life <= 0) { particles.splice(i, 1); continue; }
      fctx.globalAlpha = p.life;
      fctx.fillStyle = p.col;
      fctx.beginPath(); fctx.arc(p.x, p.y, 2.3, 0, 6.283); fctx.fill();
    }
    fctx.globalCompositeOperation = "source-over";
    for (var j = petals.length - 1; j >= 0; j--) {
      var q = petals[j];
      q.ph += 0.03; q.rot += q.vr; q.y += q.vy; q.x += Math.sin(q.ph) * 0.9;
      if (q.y > innerHeight + 20) { if (t < fxEnd) petals[j] = petal(); else petals.splice(j, 1); continue; }
      fctx.globalAlpha = 0.9;
      fctx.save(); fctx.translate(q.x, q.y); fctx.rotate(q.rot);
      fctx.fillStyle = q.col;
      fctx.beginPath(); fctx.ellipse(0, 0, q.size, q.size * 0.55, 0, 0, 6.283); fctx.fill();
      fctx.restore();
    }
    fctx.globalAlpha = 1;
    if (t < fxEnd || particles.length || petals.length) requestAnimationFrame(fxFrame);
    else { fxRunning = false; fctx.clearRect(0, 0, innerWidth, innerHeight); }
  }
  function fireworks(ms) {
    if (reduceMotion) return;
    sizeCanvas(fx, fctx);
    fxEnd = performance.now() + ms;
    for (var i = 0; i < 70; i++) petals.push(petal());
    if (!fxRunning) { fxRunning = true; requestAnimationFrame(fxFrame); }
  }
  addEventListener("resize", function () { sizeCanvas(amb, actx); if (fxRunning) sizeCanvas(fx, fctx); });

  /* ---------- live RDP Auto status -> celebration ---------- */
  var celebrateEl = $("celebrate"), celebrateTimer = null;
  function closeCelebrate() { celebrateEl.hidden = true; clearTimeout(celebrateTimer); }
  $("celebrate-close").addEventListener("click", closeCelebrate);
  function celebrate(s) {
    stats.granted += 1; save(); showTotals();
    $("celebrate-text").textContent = (s.state === "ready" ? "Đã tới màn hình đăng nhập " : "Đã vào được desktop ") +
      (s.ip || IP) + ". Cầu được ước thấy lần thứ " + stats.granted + ".";
    celebrateEl.hidden = false;
    replay(celebrateEl, "show");
    fireworks(7000);
    soundBell();
    clearTimeout(celebrateTimer);
    celebrateTimer = setTimeout(closeCelebrate, 15000);
  }
  var live = $("live"), lastState = null, IN = { connected: true, ready: true };
  window.rdpStatus = function (s) {
    if (!s || !s.state) return;
    live.hidden = false;
    live.className = "live " + s.state;
    $("live-text").textContent = (LIVE[s.state] || s.state) + (s.detail ? " · " + s.detail : "");
    $("live-time").textContent = s.time || "";
    if (IN[s.state] && lastState !== null && !IN[lastState]) celebrate(s);
    lastState = s.state;
  };
  function poll() {
    var el = document.createElement("script");
    el.src = STATUS_FILE + "?t=" + Date.now();
    el.onload = el.onerror = function () { el.remove(); };
    document.head.appendChild(el);
  }
  poll();
  setInterval(poll, 1500);
})();
</script>
</body>
</html>
'''
