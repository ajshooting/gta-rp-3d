// おまかせ（自動切り替え）の台本。director.mjs が作る。各行 = [陣営, [切り替える時刻, 人], …]。上から窓1〜4
export const MADE = '79cc2df6b5'; // 作ったときの data.js と tracks.js の印
export const PLAN = null;
// 3Dの視点。早さごとに [切り替える時刻, 中心にする人（'*' は全体）]。同じ早さの窓に映っている人を優先してある
export const SHOTS = {
  'ふつう': [[75600,"b"],[75638,"*"]],
};
