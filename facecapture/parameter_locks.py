"""Conditional live parameter holds. Raw calibrated input is never overwritten."""
from dataclasses import dataclass, asdict
from math import isfinite
from pathlib import Path
import json
import os
import tempfile

from .mapping import NEUTRAL
from .idle_profile import config_path
from .idle import smooth


@dataclass(frozen=True)
class LockRule:
    enabled: bool = False
    value: float = 0.
    source: str = ""
    conditional: bool = True
    low: float = 0.
    high: float = 1.
    hysteresis: float = 0.
    release: float = .12
    restore: float = .22


def rules_path():
    return config_path().with_name("parameter-locks.json")


def num(value, default, low=-1000., high=1000.):
    try:
        return min(high,max(low,float(value))) if type(value) in (int,float) and isfinite(value) else default
    except (OverflowError, ValueError):
        return default


def load_rules(path=None):
    try:
        data = json.loads(Path(path or rules_path()).read_text(encoding="utf-8"))
        data = data.get("rules", {}) if isinstance(data,dict) else {}
        if not isinstance(data,dict):
            return {}
    except (OSError,ValueError,TypeError):
        return {}
    result={}
    for key, row in data.items():
        if key not in NEUTRAL or not isinstance(row,dict):
            continue
        source = row.get("source", key)
        if not isinstance(source,str) or source not in NEUTRAL:
            continue
        low, high = num(row.get("low"),0.),num(row.get("high"),1.)
        if low > high:
            continue
        result[key] = LockRule(
            enabled=row.get("enabled") is True, value=num(row.get("value"),NEUTRAL[key]),
            source=source, conditional=row.get("conditional") is not False,
            low=low, high=high, hysteresis=num(row.get("hysteresis"),0.,0.,1000.),
            release=num(row.get("release"),.12,.02,3.), restore=num(row.get("restore"),.22,.02,3.))
    return result


def save_rules(rules,path=None):
    path=Path(path or rules_path());path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=".parameter-locks-",suffix=".json")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump({"version":1,"rules":{k:asdict(v) for k,v in rules.items()}},f,
                      ensure_ascii=False,indent=2,allow_nan=False)
            f.write("\n")
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def default_rule(target,specs):
    spec=specs[target]
    return LockRule(value=spec.default,source=target,low=spec.low,high=spec.high)


def resolved_rule(rule,target,specs):
    source=rule.source or target
    if target not in specs or source not in specs:
        return None
    value=specs[target].clamp(rule.value)
    lo,hi=specs[source].clamp(rule.low),specs[source].clamp(rule.high)
    if lo>hi:
        return None
    margin=min(max(0.,rule.hysteresis),(hi-lo)/2.)
    return LockRule(rule.enabled,value,source,rule.conditional,lo,hi,margin,
                    max(.02,min(3.,rule.release)),max(.02,min(3.,rule.restore)))


@dataclass
class Transition:
    last: float
    anchor: float
    started: float
    holding: bool
    fixed: float
    duration: float


class ConditionalLocks:
    def __init__(self):
        self.states={}
        self.readouts={}
        self.raw={}

    def reset(self):
        self.states.clear()
        self.readouts.clear()
        self.raw.clear()

    def apply(self,raw,now,rules,specs,*,active=True,valid=True):
        # The source of EVERY rule is the same pre-lock native input, even if
        # source is itself another locked parameter. This prevents feedback.
        self.raw=dict(raw)
        self.readouts={}
        if not active:
            self.states.clear()
            return dict(raw)
        output=dict(raw)
        for key in list(dict.fromkeys([*rules,*self.states])):
            if key not in raw or key not in specs:
                self.states.pop(key,None);continue
            rule=resolved_rule(rules[key],key,specs) if key in rules else None
            usable=rule is not None and rule.enabled and rule.source in raw
            state=self.states.get(key)
            if not usable and state is None:
                continue
            trigger=specs[rule.source].clamp(raw[rule.source]) if usable else None
            native=specs[key].clamp(raw[key])
            if usable and valid:
                if not rule.conditional:
                    holding=True
                elif state is not None and not state.holding:
                    # Don't inset boundaries which can't be crossed by a native value.
                    source_spec=specs[rule.source]
                    lower=rule.low+(rule.hysteresis if rule.low>source_spec.low else 0.)
                    upper=rule.high-(rule.hysteresis if rule.high<source_spec.high else 0.)
                    holding=lower <= trigger <= upper
                else:
                    holding=rule.low <= trigger <= rule.high
            else:
                # No valid face means no threshold evaluation; release gracefully
                # to the mapper's existing loss behavior / standby transition.
                holding=False
            fixed=rule.value if usable else (state.fixed if state else native)
            if state is None:
                state=Transition(native,native,now,holding,fixed,rule.restore if holding else 0.)
                self.states[key]=state
            elif holding!=state.holding or (holding and fixed!=state.fixed):
                # Anchor at the last delivered value on BOTH transitions,
                # including rapid reversals and edits mid-transition.
                state.anchor=state.last
                state.started=now
                state.duration=(rule.restore if holding else rule.release) if usable else .12
                state.holding=holding
                state.fixed=fixed
            goal=fixed if holding else native
            weight=1. if state.duration<=0 else smooth((now-state.started)/state.duration)
            state.last=specs[key].clamp(state.anchor*(1-weight)+goal*weight)
            output[key]=state.last
            if not valid:
                status="追踪丢失 · 释放中" if weight<1 else "等待人脸"
            elif holding:
                status="固定" if weight>=1 else "恢复中"
            else:
                status="跟随面捕" if weight>=1 else "释放中"
            if usable:
                self.readouts[key]=(native,trigger,state.last,status)
            if not usable and weight>=1:
                self.states.pop(key,None)
        return output
