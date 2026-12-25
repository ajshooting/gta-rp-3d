// おまかせ（自動切り替え）の台本。director.mjs が作る。各行 = [陣営, [切り替える時刻, 人], …]。上から窓1〜4
export const MADE = 'f3fcd3f3fe'; // 作ったときの data.js と tracks.js の印
export const PLAN = {
  'ゆったり': [
    ["gang",[73410,"kuzuha"],[73513,"karubi"],[73615,"atto"],[73698,"kuzuha"],[73771,"sasa"],[73886,"meloco"],[73964,"yugiri"],[74039,"ema"],[74056,"kuri"],[74102,"yugiri"],[74114,"ebio"],[74153,"atto"],[74210,"meloco"],[74243,"yugiri"],[74346,"meloco"],[74360,"yugiri"]],
    ["gang",[73410,"kuri"],[73483,"atto"],[73576,"kuzuha"],[73682,"meloco"],[73788,"karubi"],[73894,"ema"],[74000,"ebio"],[74095,"ririmu"],[74210,"peinto"],[74286,"karubi"],[74381,"ema"]],
    ["police",[73410,"hira"],[73518,"hetel"],[73571,"akari"],[73623,"tsuki"],[73677,"mia"],[73776,"duke"],[73821,"ariken"],[73890,"maitake"],[73969,"toko"],[74065,"maitake"],[74131,"hetel"],[74226,"maitake"],[74248,"civa"],[74315,"akari"],[74355,"civa"]],
    ["police",[73410,"root"],[73473,"donuku"],[73571,"root"],[73619,"mainy"],[73726,"kazari"],[73832,"nazuna"],[73977,"duke"],[74084,"donuku"],[74136,"ariken"],[74193,"maitake"],[74211,"nazuna"],[74291,"astel"]],
  ],
  'ふつう': [
    ["gang",[73410,"ema"],[73483,"atto"],[73519,"peinto"],[73615,"atto"],[73697,"kuzuha"],[73771,"sasa"],[73797,"kuzuha"],[73811,"sasa"],[73886,"meloco"],[73964,"yugiri"],[74039,"ema"],[74056,"kuri"],[74102,"yugiri"],[74114,"ebio"],[74153,"atto"],[74210,"meloco"],[74243,"peinto"],[74286,"karubi"],[74303,"yugiri"],[74346,"meloco"],[74360,"yugiri"]],
    ["gang",[73410,"kuri"],[73471,"kuzuha"],[73532,"sasa"],[73598,"kuzuha"],[73666,"sasa"],[73728,"ema"],[73787,"ririmu"],[73847,"peinto"],[73946,"ema"],[74024,"ebio"],[74095,"karubi"],[74129,"ririmu"],[74210,"peinto"],[74228,"yugiri"],[74298,"ema"],[74369,"karubi"]],
    ["police",[73410,"hira"],[73506,"hetel"],[73572,"akari"],[73641,"mainy"],[73715,"mia"],[73776,"kazari"],[73816,"ariken"],[73891,"maitake"],[73959,"hiura"],[74019,"toko"],[74075,"maitake"],[74134,"ariken"],[74158,"hetel"],[74223,"maitake"],[74248,"nazuna"],[74281,"hiura"],[74293,"civa"],[74315,"kazari"],[74355,"civa"]],
    ["police",[73410,"root"],[73476,"donuku"],[73527,"hiura"],[73590,"tsuki"],[73683,"root"],[73746,"nazuna"],[73853,"mia"],[73920,"nazuna"],[74034,"hiura"],[74086,"donuku"],[74142,"kazari"],[74193,"maitake"],[74208,"nazuna"],[74225,"civa"],[74276,"duke"],[74341,"astel"]],
  ],
  'こまめ': [
    ["gang",[73410,"kuri"],[73446,"ririmu"],[73483,"atto"],[73519,"peinto"],[73576,"kuri"],[73615,"atto"],[73649,"kuzuha"],[73658,"atto"],[73699,"kuzuha"],[73771,"ebio"],[73797,"kuzuha"],[73811,"ebio"],[73843,"sasa"],[73886,"kuri"],[73921,"ema"],[73964,"yugiri"],[74003,"atto"],[74014,"yugiri"],[74042,"ema"],[74056,"ebio"],[74068,"kuri"],[74102,"yugiri"],[74117,"ririmu"],[74132,"ebio"],[74153,"atto"],[74210,"meloco"],[74243,"yugiri"],[74258,"peinto"],[74286,"karubi"],[74311,"yugiri"],[74346,"meloco"],[74360,"yugiri"]],
    ["gang",[73410,"peinto"],[73462,"sasa"],[73491,"kuzuha"],[73528,"ririmu"],[73566,"sasa"],[73598,"kuzuha"],[73634,"sasa"],[73678,"meloco"],[73714,"atto"],[73745,"sasa"],[73777,"ema"],[73803,"sasa"],[73828,"kuri"],[73862,"ebio"],[73895,"peinto"],[73945,"meloco"],[73979,"ema"],[74027,"karubi"],[74061,"yugiri"],[74083,"ebio"],[74095,"karubi"],[74131,"meloco"],[74170,"ririmu"],[74210,"peinto"],[74253,"ema"],[74263,"yugiri"],[74306,"kuri"],[74339,"karubi"],[74373,"ririmu"],[74407,"karubi"]],
    ["police",[73410,"hira"],[73457,"ariken"],[73467,"hira"],[73506,"root"],[73533,"hetel"],[73571,"akari"],[73620,"mainy"],[73629,"tsuki"],[73683,"toko"],[73719,"donuku"],[73753,"mia"],[73782,"kazari"],[73817,"ariken"],[73889,"maitake"],[73926,"toko"],[73935,"maitake"],[73969,"hiura"],[74008,"akari"],[74037,"toko"],[74058,"hiura"],[74085,"maitake"],[74136,"ariken"],[74158,"hetel"],[74221,"maitake"],[74248,"nazuna"],[74275,"hiura"],[74301,"civa"],[74316,"astel"],[74365,"civa"],[74412,"astel"],[74421,"civa"]],
    ["police",[73410,"root"],[73421,"nazuna"],[73474,"donuku"],[73514,"ariken"],[73549,"hiura"],[73581,"root"],[73609,"mia"],[73644,"mainy"],[73673,"mia"],[73704,"root"],[73738,"astel"],[73792,"duke"],[73833,"kazari"],[73868,"astel"],[73916,"duke"],[73953,"mainy"],[73988,"donuku"],[74022,"astel"],[74078,"toko"],[74107,"donuku"],[74141,"astel"],[74193,"maitake"],[74210,"tsuki"],[74226,"civa"],[74268,"root"],[74296,"duke"],[74326,"kazari"],[74355,"duke"],[74397,"tsuki"]],
  ],
};
// 3Dの視点。早さごとに [切り替える時刻, 中心にする人（'*' は全体）]。同じ早さの窓に映っている人を優先してある
export const SHOTS = {
  'ゆったり': [[73410,"hira"],[73506,"atto"],[73520,"hetel"],[73572,"akari"],[73617,"atto"],[73699,"kuzuha"],[73772,"sasa"],[73844,"ariken"],[73890,"maitake"],[73966,"yugiri"],[74039,"toko"],[74058,"kuri"],[74103,"yugiri"],[74117,"ririmu"],[74132,"ebio"],[74154,"hetel"],[74226,"meloco"],[74245,"civa"],[74316,"akari"],[74347,"astel"],[74361,"civa"]],
  'ふつう': [[73410,"hira"],[73506,"atto"],[73520,"hetel"],[73572,"akari"],[73617,"atto"],[73699,"kuzuha"],[73772,"sasa"],[73798,"kuzuha"],[73815,"ariken"],[73891,"maitake"],[73966,"yugiri"],[74039,"toko"],[74057,"hiura"],[74086,"kuri"],[74102,"yugiri"],[74116,"karubi"],[74132,"ebio"],[74154,"hetel"],[74224,"meloco"],[74244,"civa"],[74316,"ema"],[74347,"astel"],[74361,"civa"]],
  'こまめ': [[73410,"hira"],[73506,"atto"],[73520,"hetel"],[73572,"akari"],[73617,"atto"],[73698,"toko"],[73716,"atto"],[73751,"kuzuha"],[73812,"ariken"],[73889,"maitake"],[73966,"yugiri"],[74039,"toko"],[74057,"hiura"],[74085,"kuri"],[74103,"yugiri"],[74117,"ririmu"],[74132,"ebio"],[74154,"hetel"],[74221,"meloco"],[74244,"hiura"],[74301,"civa"],[74316,"astel"],[74361,"civa"]],
};
