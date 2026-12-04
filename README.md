# 真题单词语法强化

在线访问：https://kuiflower.github.io/japanese-realquestion-wordsgrammer/

仅黑夜模式：读音 + 中文意思强化，不是做题站。

数据来源 Google 表格（只用这两个页签）：

- [N2真题单词 / N2真题语法](https://docs.google.com/spreadsheets/d/19caNBUOWrRwjFaWqPOrfXEPkk2BnqR-t_VRznNRpjLE/edit?usp=sharing)
- 按表头日期列（如 `2026.7`、`2025.12`）拆成各套 `data/sets/{年-月}-n2-words|grammar/`

## 本地打开

```bash
cd japanese-realquestion-wordsgrammer
python3 -m http.server 5173
```

浏览器访问：http://127.0.0.1:5173/

## 功能

- 首页：收藏 / 所有单词 / 真题列表
- 练词：听写遮挡、题号跳转、收藏、题卡自动播放、底栏切题与重播（双击重播播中文）
- 设置：日/中文音色、间隔、语速、循环、睡觉定时等
- 浏览器 TTS

## 表格更新后同步

你在「N2真题单词」「N2真题语法」里加完内容后告诉我，或本地执行：

```bash
python3 scripts/import_from_sheet.py --download
# 新增词头若缺读音/释义/例句，再补全后：
python3 scripts/validate_sets.py
python3 scripts/build_bundle.py
```

- `--download` 会拉取公开 CSV 到 `data/raw/sheets/`
- 单词页：一列一个考试月
- 语法页：日期列是语法点，右侧空表头列是中文释义
- 已有扩充字段会尽量保留；新词需要再补 `kana` / `meaning` / 例句

## 词库位置

`data/sets/{套卷id}/meta.json` + `words.json` → 打包为 `assets/js/bundle.js`。
