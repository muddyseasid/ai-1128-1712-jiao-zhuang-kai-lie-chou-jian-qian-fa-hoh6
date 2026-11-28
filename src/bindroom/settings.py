from datetime import datetime

TITLE = '胶装开裂抽检签发'
MODEL_LABEL = '高斯朴素贝叶斯'
TARGET_NAME = '开裂概率'
CLASSIFIER = True
TARGET_MAX = 1
HIGH_FIRST = True
QUANTILE = None
EXPOSURE_LIMIT = 0.6
SIGNALS = (('glue_c', '胶槽温度/℃', 135.0, 184.0), ('spine_mm', '书脊厚度/mm', 3.0, 34.0), ('stock_gsm', '内文克重/gm²', 54.0, 190.0))
COHORTS = ('平胶装', '覆膜封面', '重磅画册')
CROSS_FIELDS = (1, 2)
MIN_GROUP = 6
CHANNELS = ('破检册数', '补印储位', '签样架')
CHANNEL_LIMITS = (10, 9, 11)
CAPACITY_LABEL = '破检册数'
AREA_LIMIT = 2
MAX_AREA_SHARES = {'覆膜封面': 3}
DEFAULT_BUDGET = 20
HISTORIC_SNAPSHOT_HOURS = 3
EMBARGO_HOURS = 48
VALIDATION_START = datetime.fromisoformat('2026-09-16T00:00:00+00:00')
EVALUATION_END = datetime.fromisoformat('2026-10-10T00:00:00+00:00')
FREEZE = datetime.fromisoformat('2026-10-15T12:00:00+00:00')
