"""One rule per target, selectable source, native threshold band and readback."""
from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import (QCheckBox,QComboBox,QDialog,QDoubleSpinBox,QFormLayout,
    QHBoxLayout,QLabel,QListWidget,QPushButton,QVBoxLayout,QWidget)

from .parameter_locks import LockRule, default_rule, resolved_rule
from .widgets import NAMES,label


def pname(key):
    return NAMES.get(key.removeprefix("Param"),key)


class LockDialog(QDialog):
    updated=Signal(object)

    def __init__(self,rules,specs,parent=None):
        super().__init__(parent)
        self.setWindowTitle("条件参数固定")
        self.resize(720,500);self.setMinimumSize(620,450)
        self.setModal(False)
        self.specs=specs
        self.rules=dict(rules)
        self.target=None
        box=QVBoxLayout(self)
        box.addWidget(label("条件参数固定","title"))
        hint=label("范围内固定；超出范围平滑跟随面捕，回到范围内平滑恢复。条件读取的是原始面捕参数，不受其他固定规则影响。")
        hint.setWordWrap(True);box.addWidget(hint)
        row=QHBoxLayout()
        self.targets=QListWidget();self.targets.setMinimumWidth(160);row.addWidget(self.targets,0)
        right=QWidget();form=QFormLayout(right);row.addWidget(right,1);box.addLayout(row,1)
        self.enabled=QCheckBox("启用该参数固定")
        self.conditional=QCheckBox("超出条件范围时解除固定")
        self.value=self.spin()
        self.source=QComboBox()
        for k in self.specs:self.source.addItem(pname(k),k)
        self.low=self.spin();self.high=self.spin();self.hyst=self.spin()
        self.release=self.spin(.02,3.,.02," 秒")
        self.restore=self.spin(.02,3.,.02," 秒")
        self.enabled.toggled.connect(self.changed)
        self.conditional.toggled.connect(self.changed)
        self.source.currentIndexChanged.connect(self.source_changed)
        for widget in [self.value,self.low,self.high,self.hyst,self.release,self.restore]:
            widget.valueChanged.connect(self.changed)
        self.info=label("等待面捕输入");self.info.setWordWrap(True)
        form.addRow("固定目标",self.enabled)
        form.addRow("固定值",self.value)
        form.addRow("条件",self.conditional)
        form.addRow("检测参数",self.source)
        form.addRow("范围下限",self.low)
        form.addRow("范围上限",self.high)
        form.addRow("恢复缓冲",self.hyst)
        form.addRow("释放过渡",self.release)
        form.addRow("恢复过渡",self.restore)
        form.addRow(self.info)
        self.feedback=label("规则自动保存；只在面捕时生效，不改变待机设置。")
        self.feedback.setWordWrap(True);box.addWidget(self.feedback)
        actions=QHBoxLayout()
        self.reset_one=QPushButton("复位当前")
        self.reset_one.clicked.connect(self.reset_current);actions.addWidget(self.reset_one)
        self.reset_all=QPushButton("全部复位")
        self.reset_all.clicked.connect(self.reset_rules);actions.addWidget(self.reset_all)
        actions.addStretch()
        done=QPushButton("完成");done.clicked.connect(self.close);actions.addWidget(done);box.addLayout(actions)
        self.targets.currentRowChanged.connect(self.select)
        self.keys=list(self.specs)
        self.rebuild_labels()
        if self.keys:self.targets.setCurrentRow(0)

    @staticmethod
    def spin(low=-1000.,high=1000.,step=.05,suffix=""):
        w=QDoubleSpinBox();w.setDecimals(3);w.setRange(low,high);w.setSingleStep(step)
        w.setSuffix(suffix);w.setKeyboardTracking(False);return w

    def rebuild_labels(self):
        row=self.targets.currentRow()
        with QSignalBlocker(self.targets):
            self.targets.clear()
            for key in self.keys:
                on=self.rules.get(key,LockRule()).enabled
                self.targets.addItem(("● " if on else "○ ")+pname(key))
            if row>=0:self.targets.setCurrentRow(row)

    def select(self,index):
        if not 0<=index<len(self.keys):return
        self.target=self.keys[index]
        rule=self.rules.get(self.target) or default_rule(self.target,self.specs)
        rule=resolved_rule(rule,self.target,self.specs) or default_rule(self.target,self.specs)
        self.load(rule)

    def load(self,r):
        widgets=[self.enabled,self.conditional,self.value,self.source,self.low,self.high,
                 self.hyst,self.release,self.restore]
        blockers=[QSignalBlocker(w) for w in widgets]
        try:
            t=self.specs[self.target];s=self.specs[r.source]
            self.enabled.setChecked(r.enabled);self.conditional.setChecked(r.conditional)
            self.value.setRange(t.low,t.high);self.value.setSingleStep(max(.01,min(.5,(t.high-t.low)/40)))
            self.value.setValue(r.value)
            self.source.setCurrentIndex(self.source.findData(r.source))
            for w in (self.low,self.high):
                w.setRange(s.low,s.high);w.setSingleStep(max(.01,min(.5,(s.high-s.low)/40)))
            self.low.setValue(r.low);self.high.setValue(r.high)
            self.hyst.setRange(0.,max(0.,(r.high-r.low)/2))
            self.hyst.setValue(r.hysteresis)
            self.release.setValue(r.release);self.restore.setValue(r.restore)
            self.condition_buttons()
        finally:del blockers

    def condition_buttons(self):
        for w in (self.source,self.low,self.high,self.hyst):
            w.setEnabled(self.conditional.isChecked())

    def source_changed(self,*_):
        source=self.source.currentData()
        if not self.target or source not in self.specs:return
        s=self.specs[source];blockers=[QSignalBlocker(w) for w in (self.low,self.high,self.hyst)]
        try:
            self.low.setRange(s.low,s.high);self.high.setRange(s.low,s.high)
            self.low.setValue(s.low);self.high.setValue(s.high)
            self.hyst.setRange(0.,max(0.,(s.high-s.low)/2));self.hyst.setValue(0.)
        finally:del blockers
        self.changed()

    def changed(self,*_):
        if self.target is None:return
        lo,hi=self.low.value(),self.high.value()
        if lo>hi:
            # Keep the range ordered without inventing another rule.
            self.feedback.setText("范围下限不得高于上限；请修正，旧规则仍有效。")
            return
        with QSignalBlocker(self.hyst):self.hyst.setMaximum((hi-lo)/2)
        r=LockRule(self.enabled.isChecked(),self.value.value(),self.source.currentData(),
                   self.conditional.isChecked(),lo,hi,self.hyst.value(),self.release.value(),self.restore.value())
        self.rules[self.target]=r;self.condition_buttons();self.rebuild_labels()
        self.updated.emit(dict(self.rules))

    def reset_current(self):
        if not self.target:return
        self.rules.pop(self.target,None);self.load(default_rule(self.target,self.specs))
        self.rebuild_labels();self.updated.emit(dict(self.rules))

    def reset_rules(self):
        self.rules.clear()
        if self.target:self.load(default_rule(self.target,self.specs))
        self.rebuild_labels();self.updated.emit({})

    def update_readout(self,readouts,raw,live):
        if not self.isVisible() or self.target is None:return
        source=self.source.currentData();rule=readouts.get(self.target)
        if not live:
            text="未追踪人脸 · 等待面捕；规则不会作用于待机姿态。"
        elif rule:
            native,trigger,out,state=rule
            text=f"{state} · 原始 {native:.3f} · 条件 {trigger:.3f} · 输出 {out:.3f}"
        else:
            value=raw.get(self.target);condition=raw.get(source)
            text=(f"未固定 · 原始 {value:.3f} · 条件 {condition:.3f}"
                  if value is not None and condition is not None else "当前参数无有效输入")
        if self.info.text()!=text:self.info.setText(text)
