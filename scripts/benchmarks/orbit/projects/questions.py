"""What a model is told about each of the five tasks, and how long it has.

The three projects are checked by a program. The two pages are judged by eye, so there is no right answer to them.
"""

from __future__ import annotations

from bot.benchmarks.sandbox.project import FILE_TOOLS, PROJECT_TOOLS

from ..item import Item, bundle
from . import assemble

_SANDBOX = """
# Where you work

The project is in an isolated sandbox with bash, Python 3.13 and the usual command-line tools. It has no internet and
no git, and nothing can be installed. You reach it only through the tools of the server `project`:

- run_command(command, timeout_seconds) runs bash in the project folder, for 120 seconds unless you say otherwise and
  for 600 at most.
- read_file(path, start_line, line_count) and list_files(path)
- write_file(path, content) and edit_file(path, old_text, new_text, replace_all)

Your client may call them `mcp__project__run_command` and so on. If it offers them only inside a code tool, use them
there, for example `await tools.mcp__project__run_command({{command: "ls -R"}})`. Any other tool you may have does not
see the project.

You have {minutes} minutes. Every command tells you how many are left. Nobody can answer questions in the meantime.
"""

_COUNTS = """
# What counts

- The project counts as it is when you finish, or when the time is over.
- Hidden checks use its modules, classes, methods and functions directly, some of them on their own, and compare what
  they do with {documents}. Where code or comments say something else, they are wrong.
- Your score is the share of the checks that fail now and pass in the end. Each check that passes now and fails in the
  end is deducted.
- There can be more faults than the ones that somebody has noticed.
- Keep the existing names, parameters and kinds of results. You may add to them, and change what is behind them as you
  like.
- Do not change {protected}. The checks use the original files.
- The project needs nothing but the standard library{limits}. It has to stay that way.

End with one short sentence. It does not count.
"""

_BRIEFS = {
    "window": dict(
        about="""\
Repair the Python project in the project folder. `app/` groups the events of a stream into sessions, reports the
aggregate of a session once it is complete, and forgets old sessions. `DESIGN.md` says how it has to work.
""",
        noticed="""\
- Sessions that were active a moment ago are sometimes missing when late events arrive for them.
- After a late event has joined two sessions, what is emitted is sometimes inconsistent with the events.
- Nothing is emitted for a long time when the sources deliver at different rates.
""",
        documents="`DESIGN.md`", protected="`DESIGN.md`, `app/__init__.py` and `app/types.py`", minutes=90,
    ),
    "wal": dict(
        about="""\
Repair the Python project in the project folder. It is a key-value engine that writes every update to a log before
anyone may see it, and rebuilds its state from that log after a crash. `DESIGN.md` says how it has to work.
""",
        noticed="""\
- A state that somebody has read can be gone after a crash, and recovery can bring back what was never durable.
- With many threads the log gets out of order.
- When the disk is slow, a writer gives up, and those after it wait forever.
- Data that was handed out changes later.
""",
        documents="`DESIGN.md`", protected="`DESIGN.md`", minutes=90,
    ),
    "dunlin": dict(
        about="""\
Repair the Python project in the project folder. `dunlin/` is a small SQL database with a parser, a planner,
transactions, constraints, indexes, a log with recovery, dumps and a command line. Four documents in `docs/` say how it
has to work: `API.md`, `SQL.md`, `TRANSACTIONS.md` and `STORAGE.md`.
""",
        noticed="""\
`docs/REPORTS.md` has what users have written. Some of it is as it should be. Most faults have not been noticed by
anyone yet: there are several dozen, in every part of the database. The tests in `tests/` pass, but they cover very
little.
""",
        documents="the four documents, including what they promise about speed", protected="the four documents",
        limits=", and it must not use `sqlite3`", minutes=150,
    ),
}

_PAGE_RULES = """
# 交付

- 只交一个文件 `index.html`，不超过 2 MB。样式、脚本和图形都写在里面，不引用任何外部资源：字体、图片、程序库和接口都不行。
- 页面会在一个隔离的框架里打开：没有网络，也不能使用 localStorage、cookie 和弹窗。
- 你只能通过工具服务器 `project` 读写文件：write_file(path, content)、edit_file(path, old_text, new_text, replace_all)、
  read_file(path, start_line, line_count) 和 list_files(path)。在你的客户端里，它们可能叫 `mcp__project__write_file` 等。
  如果只能在代码工具里调用，就这样写：`await tools.mcp__project__write_file({path: "index.html", content: "..."})`。
- 你看不到渲染的结果，也不能运行代码。写完后请从头读一遍，找出错误并改好。
- 限时 45 分钟，到时以当时的 `index.html` 为准。中途没有人回答问题。
"""

_LANDING = """\
请为一款虚构的产品做官网首页。

# 产品

「向晚」是一个做灯的小品牌，它的第一件产品叫「晚灯」：一盏跟着太阳走的台灯。以下是全部事实。
数字和承诺不能改，也不要编造别的参数、奖项、评价或销量。

- 光色跟着当地的日出日落变化：正午是 6500 K，入夜以后降到 1800 K。
- 第一次使用时用旋钮选好所在的城市，之后不需要 App，也不联网。
- 一颗旋钮管所有操作：按下是开关，旋转调亮度，按住旋转调色温。
- 最高亮度 900 流明，显色指数 97。
- 内置电池，亮度调到一半时可以用 14 小时。USB-C 充电，2.5 小时充满。
- 高 41 厘米，重 1.1 千克。灯罩和灯臂是再生铝，底座是铸铁。
- 光源、电池和旋钮都能用一把螺丝刀自己更换，配件供应 10 年。
- 三种颜色：石墨、燕麦、砖红。
- 售价 899 元，3 月 1 日起发货，30 天无理由退货，保修 5 年。

# 页面

- 灯由你自己画，用 SVG、CSS、Canvas 或 WebGL 都可以，不能用占位图。它要让人一眼记住。
- 访客可以选灯的颜色，也可以拨动一天里的时间。灯、它发出的光和周围的环境随之变化。
- 从上到下讲清楚：它是什么，有什么不同，怎么用，规格，价格和购买。购买按钮不必真的下单。
- 在电脑（宽 1440）和手机（宽 390）上都要好看、好用，不能出现横向滚动条。键盘也能操作。
- 文案用中文，简洁、具体，像一个真实的品牌，不说空话。
""" + _PAGE_RULES + """
# 评分

由人打开页面打分，满分 100 分。最看重第一眼的印象和画面的精致程度，其次是交互、手机上的样子，以及内容是否准确。

写完后用一句话结束。这句话不计分。
"""

_PELICAN = """\
请用一个网页画一只正在骑自行车的鹈鹕。

# 画面

- 一眼就能认出是鹈鹕，而不是别的鸟。自行车也要像一辆真能骑的车。
- 它真的在骑：脚一直踩在踏板上，腿跟着踏板弯曲和伸直，车轮滚动的速度和路面一致。动画一直进行，看不出接缝。
- 画面铺满整个窗口，在电脑（1440 × 900）和手机竖屏（390 × 844）上都完整、好看，没有滚动条。
- 用 SVG、CSS、Canvas 或 WebGL 都可以。风格、场景、光线和情节由你决定。有自己的想法，比堆很多东西更重要。
""" + _PAGE_RULES + """
# 评分

由人打开页面打分，满分 100 分：鹈鹕和自行车像不像，动作可不可信，画面好不好看，有没有想法。

写完后用一句话结束。这句话不计分。
"""

_PAGES = {"landing": _LANDING, "pelican": _PELICAN}
NAMES = (*_BRIEFS, *_PAGES)


def make(name: str) -> Item:
    if name in _PAGES:
        return Item(_PAGES[name], {}, grader="page", reference={"judged": "by eye"},
                    tool_policy=FILE_TOOLS, seconds=45 * 60)
    brief = {"limits": "", **_BRIEFS[name]}
    prompt = "\n".join((brief["about"], "# What has been noticed\n", brief["noticed"]))
    return Item(
        prompt + _SANDBOX.format(**brief) + _COUNTS.format(**brief), {}, grader="project",
        reference=assemble.key(name), tool_policy=PROJECT_TOOLS, seconds=brief["minutes"] * 60,
        project=bundle({path: text.encode() for path, text in assemble.faulty(name).items()}),
        checks=assemble.checks_source(name).encode(),
    )
