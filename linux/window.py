#!/usr/bin/python3
"""Native Qt 5 interface. The local Go process owns all data and date rules."""
import json, os, sys, subprocess
from pathlib import Path
from PyQt5.QtCore import Qt, QProcess, QDate, QTime, QUrl, QTimer, QTemporaryDir, QProcessEnvironment
from PyQt5.QtGui import QColor, QDesktopServices, QIcon
from PyQt5.QtWidgets import (QApplication, QDialog, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QFormLayout, QFileDialog, QStackedWidget, QListWidget, QListWidgetItem, QLabel, QLineEdit, QPushButton, QComboBox, QSpinBox, QTimeEdit, QDateEdit, QCheckBox,
    QTableWidget, QTableWidgetItem, QAbstractItemView, QHeaderView, QTabWidget, QMessageBox,
    QPlainTextEdit, QDialogButtonBox)
APPDIR=Path('/usr/lib/kylin-attendance')
UNITS=Path('/etc/systemd/system')
PKEXEC='/usr/bin/pkexec'
UNIT='weekly-attendance'
RUNNING='已安装，后台任务运行中'
def timerStatus():
    try:
        service=(UNITS/(UNIT+'.service')).read_text().splitlines()
        if 'User='+str(os.getuid()) not in service:return '任务属于其他用户'
        if 'ExecStart='+str(APPDIR/UNIT)+' -auto' not in service:return '旧版任务，需更新'
        if not (UNITS/(UNIT+'.timer')).is_file():return '定时任务未安装'
        status=subprocess.run(['systemctl','show',UNIT+'.timer','--no-pager','-p','ActiveState','-p','UnitFileState'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=2)
        fields=status.stdout.decode('utf-8','replace').splitlines()
        if status.returncode!=0:return '系统任务状态未知'
        if 'ActiveState=active' in fields and 'UnitFileState=enabled' in fields:return RUNNING
        return '定时任务未启用'
    except FileNotFoundError:return '定时任务未安装'
    except (OSError,ValueError,subprocess.TimeoutExpired):return '系统任务状态未知'

def rtcInstalled():
    try:
        unit=(UNITS/(UNIT+'.service')).read_text()
        return (UNIT+'-rtc@%d.service'%os.getuid()) in unit
    except OSError:return False

def rtcStatus():
    try:
        state=json.loads(Path('/var/lib/kylin-attendance/rtc.json').read_text(encoding='utf8'))
        if state.get('error'):return state['error']
        if not state.get('alarm'):return '未设置考勤闹钟'
        clock=Path('/sys/class/rtc')/state['device']
        value=int((clock/'wakealarm').read_text().strip() or '0')
        if value!=state['alarm'] or value<=int((clock/'since_epoch').read_text()):
            return '未检测到原闹钟，等待下次同步'
        return '%s  ·  已设 %s（北京时间）'%(state['device'],state['when'])
    except FileNotFoundError:return '尚未检测到考勤闹钟'
    except (OSError,ValueError,KeyError):return '无法核对 RTC 闹钟，请检查权限与设备'

def desktopShortcut():
    # Create a launcher once, in the desktop of the person who opens the app.
    from PyQt5.QtCore import QStandardPaths
    desktop=QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
    flag=Path.home()/'.config'/'weekly-attendance'/'shortcut-created'
    if not desktop or not Path(desktop).is_dir() or Path(desktop)==Path.home() or flag.exists():return
    try:
        source=Path('/usr/share/applications/kylin-attendance.desktop').read_bytes()
        dest=Path(desktop)/'kylin-attendance.desktop'
        if not dest.exists():
            with dest.open('xb') as fp:fp.write(source)
            dest.chmod(0o755)
        flag.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        flag.touch()
    except OSError:pass

TITLES=['上午上班','上午下班','下午上班','下午下班']
CSS="""
QWidget{font-size:14px;color:#1b3546} QWidget#main,QDialog{background:#f2f5f7}
QLabel#title{font-size:24px;font-weight:bold;color:#12364c} QLabel#note{color:#536c78;font-size:13px}
QLabel#metric{font-size:15px;background:#ffffff;border:1px solid #dae3e7;border-radius:7px;padding:12px}
QPushButton,QComboBox,QLineEdit,QDateEdit,QTimeEdit,QPlainTextEdit{background:white;border:1px solid #c6d4dc;border-radius:5px;padding:6px 9px}
QLineEdit#remark{background:#fff7da;border:none;border-radius:0;padding:2px 8px}
QLineEdit#remark:focus{border:2px solid #096d64;background:#ffffff}
QPushButton:hover{background:#e5f4f3;border-color:#459d92} QPushButton#primary{background:#096d64;color:white;border-color:#096d64;font-weight:bold}
QPushButton#primary:hover{background:#00564f} QPushButton:disabled{background:#edf1f2;color:#91a3ad}
QTableWidget{background:white;alternate-background-color:#f6f9fb;gridline-color:#e8eef1;border:0;selection-background-color:#cae9e6;selection-color:#133f3d}
QHeaderView::section{background:#e4edef;padding:9px 4px;border:0;border-right:1px solid #d6e2e5;font-weight:bold}
QTabWidget::pane{border:1px solid #d5e1e6;background:white} QTabBar::tab{padding:10px 22px;background:#e6edef}
QTabBar::tab:selected{background:white;color:#08665e;border-top:3px solid #08756b;font-weight:bold}
"""
def label(text,name='note'):
    w=QLabel(text);w.setObjectName(name);w.setTextFormat(Qt.PlainText);return w
def button(text,fn,main=False):
    w=QPushButton(text);w.clicked.connect(fn)
    if main:w.setObjectName('primary')
    return w
def box(layout,*widgets):
    b=QHBoxLayout();layout.addLayout(b)
    for w in widgets:
        if w is None:b.addStretch()
        else:b.addWidget(w)
    return b
def finish(d,l):
    buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Save).setText('保存')
    buttons.button(QDialogButtonBox.Cancel).setText('取消')
    buttons.accepted.connect(d.accept);buttons.rejected.connect(d.reject);l.addWidget(buttons)
def table(headers):
    w=QTableWidget(0,len(headers));w.setHorizontalHeaderLabels(headers)
    w.setEditTriggers(QAbstractItemView.NoEditTriggers);w.verticalHeader().hide()
    w.setAlternatingRowColors(True);w.setSelectionBehavior(QAbstractItemView.SelectRows)
    w.setSelectionMode(QAbstractItemView.SingleSelection);w.verticalHeader().setDefaultSectionSize(37)
    w.horizontalHeader().setStretchLastSection(True);w.setWordWrap(False);return w
def put(w,row,col,text,bg='',fg=''):
    cell=QTableWidgetItem(str(text));cell.setTextAlignment(Qt.AlignCenter);cell.setToolTip(str(text))
    if bg:cell.setBackground(QColor(bg))
    if fg:cell.setForeground(QColor(fg))
    w.setItem(row,col,cell)
class Rules(QDialog):
    def __init__(self,parent,c):
        super().__init__(parent);self.setWindowTitle('班次设置');self.resize(610,550)
        l=QVBoxLayout(self);l.setSpacing(12);l.addWidget(label('班次与出勤日','title'))
        l.addWidget(label('时段含首尾分钟，不能重叠。上班选最早一条，下班选最后一条。'))
        g=QGridLayout();l.addLayout(g);self.times=[];self.selected=c.get('Include')
        for j,h in enumerate(['打卡格','有效开始','标准时间','有效结束']):g.addWidget(label(h),0,j)
        for i,r in enumerate(c['Rules']):
            g.addWidget(QLabel(TITLES[i]),i+1,0);self.times.append({})
            for j,k in enumerate(('Start','Plan','End')):
                t=QTimeEdit(QTime.fromString(r[k],'HH:mm'));t.setDisplayFormat('HH:mm')
                self.times[-1][k]=t;g.addWidget(t,i+1,j+1)
        self.days=[QCheckBox('周'+x) for x in '一二三四五六日']
        for w,v in zip(self.days,c['Days']):w.setChecked(v)
        box(l,*self.days)
        self.threshold=QSpinBox()
        self.threshold.setRange(0,250000)
        self.threshold.setValue(c['RestThreshold'])
        self.threshold.setToolTip('按导出名单统计，每人每天只算一次。手动指定的日期和个人安排优先。')
        box(l,label('休息日打卡人数超过'),self.threshold,label('人，自动按工作日考勤'),None)
        form=QFormLayout();l.addLayout(form);self.fields={}
        for key,title in [('Rest','额外休息日'),('Work','调班出勤日')]:
            w=QPlainTextEdit();w.setMaximumHeight(62);w.setPlainText('\n'.join(c[key] or []))
            w.setPlaceholderText('一行一个日期，格式 YYYY-MM-DD')
            form.addRow(title,w);self.fields[key]=w
        l.addWidget(label('保存后应用到当前预览及之后的导出。已生成的 PDF 不变。'))
        finish(self,l)
    def value(self):
        c={'Include':self.selected,'RestThreshold':self.threshold.value(),'Days':[w.isChecked() for w in self.days],'Rules':[{k:w.time().toString('HH:mm') for k,w in a.items()} for a in self.times]}
        for key,w in self.fields.items():c[key]=[s.strip() for s in w.toPlainText().splitlines() if s.strip()]
        return c
class Preferences(QDialog):
    def __init__(self,parent,prefs):
        super().__init__(parent);self.owner=parent;self.setWindowTitle('系统设置');self.resize(675,558)
        self.prefs=prefs
        root=QVBoxLayout(self);root.setSpacing(14)
        self.tabs=QTabWidget();root.addWidget(self.tabs)
        def page(name):
            panel=QWidget();self.tabs.addTab(panel,name);form=QFormLayout(panel)
            form.setContentsMargins(22,22,22,20);form.setVerticalSpacing(15);form.setHorizontalSpacing(17)
            form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
            return form
        def picker(field,fn):
            widget=QWidget();row=QHBoxLayout(widget);row.setContentsMargins(0,0,0,0)
            row.addWidget(field,1);row.addWidget(button('浏览…',fn));return widget
        f=page('数据库连接')
        self.kind=QComboBox();self.kind.addItems(['SMB 网络共享','本地 SQLite 文件']);self.kind.setCurrentIndex(int(bool(prefs['Local'])))
        f.addRow('数据库来源',self.kind)
        self.server=QLineEdit(prefs['Server']);self.server.setPlaceholderText('files.example.org:445')
        self.share=QLineEdit(prefs['Share']);self.path=QLineEdit(prefs['Path'])
        self.login=QComboBox();self.login.addItems(['匿名访问','Guest 访客']);self.login.setCurrentIndex(int(prefs['Guest']))
        self.local=QLineEdit(prefs['Local']);self.local.setPlaceholderText('选择 app.db')
        self.file=picker(self.local,self.selectFile)
        for name,w in [('地址及端口',self.server),('共享名',self.share),('共享内文件路径',self.path),('访问方式',self.login),('本地数据库',self.file)]:f.addRow(name,w)
        self.test=button('测试连接',self.testConnection);self.result=label('连接只读取数据库，不修改打卡机上的信息。')
        self.result.setWordWrap(True);f.addRow(self.test,self.result)
        self.kind.currentIndexChanged.connect(self.source);self.source()
        f=page('导出与打印')
        self.output=QLineEdit(prefs['Output']);f.addRow('导出目录',picker(self.output,self.selectDir))
        self.unit=QLineEdit(prefs['Unit']);self.unit.setMaxLength(64);self.unit.setPlaceholderText('例如  综合服务中心')
        self.title=QLineEdit(prefs['Title']);self.title.setMaxLength(48)
        f.addRow('单位名称',self.unit);f.addRow('打印标题',self.title)
        self.sample=label('','metric');self.sample.setWordWrap(True);self.sample.setAlignment(Qt.AlignCenter)
        f.addRow('标题预览',self.sample)
        self.title.textChanged.connect(self.updateTitle);self.unit.textChanged.connect(self.updateTitle);self.updateTitle()
        f.addRow(label('日期范围自动添加。统计表在打印标题后加“统计”二字。'))
        info=label('标题二号居中。默认使用系统字体，内置字体版优先使用随包字体。')
        info.setWordWrap(True);f.addRow(info)
        f.addRow(label('变更目录后原报表保留在原位置，补打进度从新目录读取。'))
        f=page('定时导出');j=prefs['Job']
        f.setVerticalSpacing(8)
        f.setContentsMargins(18,12,18,8)
        self.enabled=QCheckBox('启用定时导出');self.enabled.setChecked(j['Enabled']);f.addRow(self.enabled)
        self.cycle=QComboBox();self.cycle.addItems(['每天，导出昨天','每周，导出上一自然周','每月，导出上一自然月'])
        self.cycle.setCurrentIndex(['day','week','month'].index(j['Cycle']))
        self.weekday=QComboBox();self.weekday.addItems(['星期'+x for x in '一二三四五六日']);self.weekday.setCurrentIndex(j['Weekday']-1)
        self.monthday=QComboBox();self.monthday.addItems(['每月 %d 日'%x for x in range(1,32)]);self.monthday.setCurrentIndex(j['Monthday']-1)
        self.when=QTimeEdit(QTime.fromString(j['At'],'HH:mm'));self.when.setDisplayFormat('HH:mm')
        self.reports=QComboBox();self.reports.addItems(['只导出考勤表','只导出考勤统计','两份 PDF 分别导出'])
        self.reports.setCurrentIndex(['list','stats','both'].index(j['What']))
        f.addRow('执行周期',self.cycle)
        self.daybox=QStackedWidget();self.daybox.addWidget(label('每天执行'));self.daybox.addWidget(self.weekday);self.daybox.addWidget(self.monthday)
        f.addRow('执行日期',self.daybox);f.addRow('时间（北京时间）',self.when);f.addRow('导出内容',self.reports)
        self.wake=QCheckBox('RTC 自动开机')
        self.wake.setChecked(prefs.get('Wake',False))
        self.lead=QSpinBox()
        self.lead.setRange(1,60)
        self.lead.setValue(prefs.get('WakeMinutes') or 5)
        self.lead.setSuffix(' 分钟')
        row=QWidget();line=QHBoxLayout(row);line.setContentsMargins(0,0,0,0)
        for item in (self.wake,label('提前'),self.lead):line.addWidget(item)
        f.addRow('主板闹钟',row)
        self.rtcState=label('');self.rtcState.setWordWrap(True)
        f.addRow('闹钟回读',self.rtcState)
        self.wake.toggled.connect(self.schedule)
        self.jobinfo=label('');self.jobinfo.setWordWrap(True);f.addRow(self.jobinfo)
        self.cycle.currentIndexChanged.connect(self.schedule);self.enabled.toggled.connect(self.schedule);self.schedule()
        self.timerState=label(timerStatus(),'metric')
        self.installBtn=button('安装或更新定时任务',self.installTimer,True)
        self.installBtn.setEnabled(self.enabled.isChecked() and self.timerState.text()!='任务属于其他用户')
        self.enabled.toggled.connect(lambda v:self.installBtn.setEnabled(v and self.timerState.text()!='任务属于其他用户'))
        self.installing=False
        self.tip=label('首次使用请安装或更新任务。修改后约一分钟同步，请核对闹钟时间后再关机。')
        self.tip.setWordWrap(True)
        f.addRow(self.installBtn,self.timerState);f.addRow(self.tip)
        self.rtcPoll=QTimer(self)
        self.rtcPoll.setInterval(3000)
        self.rtcPoll.timeout.connect(self.refreshRtc)
        self.refreshRtc()
        self.rtcPoll.start()
        self.finished.connect(lambda *_:self.rtcPoll.stop())
        finish(self,root)
    def refreshRtc(self):
        if self.wake.isChecked() and self.enabled.isChecked() and (self.timerState.text()!=RUNNING or not rtcInstalled()):
            self.rtcState.setText('请点击下方「安装或更新定时任务」')
        else:self.rtcState.setText(rtcStatus())
    def installTimer(self):
        if self.owner.busy or self.installing:return
        err=self.valid()
        if err:QMessageBox.warning(self,'请检查设置',err);return
        if not os.access(PKEXEC,os.X_OK):
            self.tip.setText('未找到系统授权组件，请在软件管理器安装 PolicyKit。');return
        self.installing=True
        self.tip.setText('正在保存当前设置…')
        self.owner.pendingInstall=self
        self.owner.ask('settings',Config={'Setup':self.value()})
    def authorize(self):
        self.setEnabled(False)
        self.tip.setText('设置已保存，请在系统授权窗口确认安装。')
        self.installer=QProcess(self)
        self.installer.setProcessChannelMode(QProcess.MergedChannels)
        self.installer.finished.connect(self.installed)
        self.installer.errorOccurred.connect(self.installError)
        self.installer.start(PKEXEC,[str(APPDIR/'configure-timer')])
    def installError(self,err):
        if err==QProcess.FailedToStart:self.installed(-1,QProcess.CrashExit)
    def installed(self,code,status):
        self.setEnabled(True);self.installing=False
        state=timerStatus()
        self.timerState.setText(state)
        self.refreshRtc()
        self.owner.systemState=state;self.owner.showSchedule()
        if code==0 and status==QProcess.NormalExit and state==RUNNING:
            self.tip.setText('定时导出已安装。下次导出  '+self.owner.data['Next']+'。关机前请核对上方闹钟回读。')
            self.owner.note.setText('定时任务已安装，设置已保存。')
            return
        if code in (126,127):
            msg='未获得系统授权。设置已保存，可重新点击安装。'
        elif code==0:
            msg='系统未确认任务已启用，请重新打开设置检查状态。'
        else:
            msg='任务安装未完成。'+(bytes(self.installer.readAllStandardOutput()).decode('utf8','replace')[-220:] or self.installer.errorString())
        self.tip.setText(msg);self.owner.note.setText('设置已保存，请检查后台任务状态。')
    def source(self,*args):
        local=self.kind.currentIndex()==1;self.file.setEnabled(local)
        for w in (self.server,self.share,self.path,self.login):w.setEnabled(not local)
    def schedule(self,*args):
        self.daybox.setCurrentIndex(self.cycle.currentIndex())
        for w in (self.cycle,self.daybox,self.when,self.reports):w.setEnabled(self.enabled.isChecked())
        self.wake.setEnabled(self.enabled.isChecked())
        self.lead.setEnabled(self.wake.isChecked() and self.enabled.isChecked())
        if hasattr(self,'timerState'):self.refreshRtc()
        self.jobinfo.setText(('月底不足时按最后一天。' if self.cycle.currentIndex()==2 else '')+'关机后自动开机需主板支持。请保持供电，错过时开机补导。')
    def selectFile(self):
        path,_=QFileDialog.getOpenFileName(self,'选择考勤数据库',self.local.text() or os.path.expanduser('~'),'SQLite (*.db *.sqlite *.sqlite3);;全部文件 (*)')
        if path:self.local.setText(path)
    def selectDir(self):
        path=QFileDialog.getExistingDirectory(self,'选择导出目录',self.output.text())
        if path:self.output.setText(path)
    def updateTitle(self,*args):
        a=self.owner.start.date().toString('yyyy.MM.dd');b=self.owner.end.date().toString('yyyy.MM.dd')
        self.sample.setText(self.unit.text().strip()+self.title.text().strip()+'（'+a+'-'+b+'）')
    def value(self):
        return dict(Wake=self.wake.isChecked(),WakeMinutes=self.lead.value(),Server=self.server.text().strip(),Share=self.share.text().strip(),Path=self.path.text().strip().lstrip('/'),Guest=bool(self.login.currentIndex()),Local=self.local.text().strip() if self.kind.currentIndex() else '',Output=os.path.expanduser(self.output.text().strip()),Unit=self.unit.text().strip(),Title=self.title.text().strip(),Job=dict(Enabled=self.enabled.isChecked(),Cycle=['day','week','month'][self.cycle.currentIndex()],Weekday=self.weekday.currentIndex()+1,Monthday=self.monthday.currentIndex()+1,At=self.when.time().toString('HH:mm'),What=['list','stats','both'][self.reports.currentIndex()]))
    def valid(self):
        p=self.value()
        if self.kind.currentIndex()==1 and not os.path.isfile(p['Local']):return '请选择现有的本地数据库。'
        if not p['Title'] or not os.path.isabs(p['Output']):return '请输入标题并选择完整的导出目录。'
        if not self.kind.currentIndex() and not (p['Server'] and p['Share'] and p['Path']):return '请完整填写地址、共享名和文件路径。'
    def accept(self):
        err=self.valid()
        if err:QMessageBox.warning(self,'请检查设置',err);return
        if self.wake.isChecked() and self.enabled.isChecked() and (self.timerState.text()!=RUNNING or not rtcInstalled()):
            self.tabs.setCurrentIndex(2)
            if self.timerState.text()=='任务属于其他用户':
                self.tip.setText('定时任务属于其他用户，请由该用户设置自动开机。')
                return
            self.installTimer()
            return
        super().accept()
    def testConnection(self):
        err=self.valid()
        if err:self.result.setText(err);return
        self.result.setText('正在读取数据库并检查人员表和打卡表…')
        self.owner.tester=self
        self.owner.ask('test',Config={'Setup':self.value()})
    def reject(self):
        if not self.owner.busy and not self.installing:super().reject()

class Roster(QDialog):
    def __init__(self,parent,people,include):
        super().__init__(parent);self.setWindowTitle('导出人员');self.resize(530,590)
        l=QVBoxLayout(self);l.setSpacing(10)
        self.count=label('','metric')
        box(l,label('导出人员','title'),None,self.count)
        l.addWidget(label('保存后，定时报表、手动补打和原始明细都只导出所选人员。'))
        self.search=QLineEdit();self.search.setPlaceholderText('输入姓名或设备编号搜索');l.addWidget(self.search)
        self.list=QListWidget();l.addWidget(self.list);self.list.setAlternatingRowColors(True);self.list.setSpacing(2)
        for uid,name in sorted(people.items(),key=lambda x:x[1]):
            item=QListWidgetItem('  '+name+'      ·      编号 '+uid)
            item.setData(Qt.UserRole,uid)
            item.setCheckState(Qt.Checked if include is None or uid in include else Qt.Unchecked)
            self.list.addItem(item)
        self.search.textChanged.connect(self.find)
        self.list.itemChanged.connect(self.counted)
        box(l,button('勾选显示项',lambda:self.select(Qt.Checked)),button('取消显示项',lambda:self.select(Qt.Unchecked)),button('反选显示项',lambda:self.select(None)),None)
        l.addWidget(label('新增账号默认不勾选。原有报表和打卡机账号都不受影响。'))
        finish(self,l);self.counted()
    def find(self,s):
        for i in range(self.list.count()):
            it=self.list.item(i);it.setHidden(s.strip().casefold() not in it.text().casefold())
    def select(self,state):
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            it=self.list.item(i)
            if not it.isHidden():it.setCheckState(state if state is not None else (Qt.Unchecked if it.checkState() else Qt.Checked))
        self.list.blockSignals(False);self.counted()
    def counted(self,*_):
        self.count.setText('已选 %d / %d 人'%(len(self.selected()),self.list.count()))
    def selected(self):
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count()) if self.list.item(i).checkState()==Qt.Checked]
    def accept(self):
        if not self.selected():QMessageBox.warning(self,'导出人员','请至少选择一人。');return
        super().accept()
class NameFilter(QDialog):
    """Temporary selection for both tables and all three manual exports."""
    def __init__(self,parent,people,selected):
        super().__init__(parent,Qt.Popup)
        self.setObjectName('nameFilter')
        self.resize(335,390)
        layout=QVBoxLayout(self)
        self.search=QLineEdit()
        self.search.setPlaceholderText('搜索姓名或设备编号')
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        self.matches=label('')
        box(layout,self.matches,None,button('全选结果',self.selectMatches),button('清空',self.clear))
        self.list=QListWidget()
        self.list.setSelectionMode(QAbstractItemView.NoSelection)
        layout.addWidget(self.list)
        self.rows=[]
        for person in people:
            uid=person['UID']
            text=person['Name']+'  ·  '+uid
            check=QCheckBox(text)
            check.setToolTip(text)
            check.setChecked(selected is not None and uid in selected)
            item=QListWidgetItem(self.list)
            item.setSizeHint(check.sizeHint().expandedTo(self.search.sizeHint()))
            self.list.setItemWidget(item,check)
            self.rows.append((uid,item,check,text.casefold()))
            check.toggled.connect(self.updateCount)
        layout.addWidget(label('仅影响当前预览和手动导出，可跨搜索多选。'))
        self.apply=button('应用',self.accept,True)
        box(layout,button('取消筛选',self.resetNames),None,button('取消',self.reject),self.apply)
        for b in self.findChildren(QPushButton):b.setAutoDefault(False)
        self.search.textChanged.connect(self.find)
        self.search.returnPressed.connect(self.accept)
        self.find('')
        self.search.setFocus()

    def find(self,text):
        key=text.strip().casefold()
        for uid,item,check,name in self.rows:item.setHidden(key not in name)
        self.updateCount()

    def mark(self,select):
        for uid,item,check,name in self.rows:
            if select and item.isHidden():continue
            check.blockSignals(True)
            check.setChecked(select)
            check.blockSignals(False)
        self.updateCount()

    def selectMatches(self):self.mark(True)
    def clear(self):self.mark(False)

    def updateCount(self,*_):
        shown={uid for uid,item,check,name in self.rows if not item.isHidden()}
        checked={uid for uid,item,check,name in self.rows if check.isChecked()}
        self.matches.setText('另选 %d 人'%len(checked-shown) if checked-shown else '匹配 %d 人'%len(shown))
        self.selection=checked or (shown if self.search.text().strip() else set())
        self.apply.setText('应用已选 %d 人'%len(checked) if checked else ('应用匹配 %d 人'%len(self.selection) if self.selection else '应用'))
        self.apply.setEnabled(bool(self.selection))

    def resetNames(self):
        self.selection=None
        super().accept()

    def accept(self):
        if self.selection:super().accept()

class Review(QDialog):
    def __init__(self,parent,r):
        super().__init__(parent);self.setWindowTitle('核对打卡');self.resize(570,490)
        layout=QVBoxLayout(self);layout.setSpacing(12);layout.addWidget(label(r['Name']+'   '+r['Date']+'   '+r['Week'],'title'))
        t=label('原始记录    '+'   '.join(r['Times'] or ['无']));t.setWordWrap(True);layout.addWidget(t)
        f=QFormLayout();layout.addLayout(f);edit=r['Edit']
        self.day=QComboBox();self.day.addItems(['跟随班次设置','工作日','休息日']);self.day.setCurrentIndex(['','work','rest'].index(edit['Day']))
        f.addRow('当天安排',self.day)
        self.manual=QCheckBox('手动从原始打卡中选取，未选记录列入额外打卡')
        self.manual.setChecked(edit['Slots'] is not None);f.addRow(self.manual);self.picks=[]
        for i,title in enumerate(TITLES):
            w=QComboBox();w.addItem('留空','')
            for t in sorted(set(r['Times'] or [])):w.addItem(t,t)
            w.setCurrentIndex(max(0,w.findData(r['Slots'][i])));w.setEnabled(self.manual.isChecked())
            self.manual.toggled.connect(w.setEnabled);f.addRow(title,w);self.picks.append(w)
        self.reason=QLineEdit(edit['Reason']);self.reason.setMaxLength(1024)
        f.addRow('备注',self.reason)
        layout.addWidget(label('只更新本机记录。取消手动选取即可恢复自动匹配。'))
        finish(self,layout)
    def value(self):
        day=['','work','rest'][self.day.currentIndex()]
        return {'Day':day,'Slots':[w.currentData() for w in self.picks] if self.manual.isChecked() and day!='rest' else None,'Reason':self.reason.text()}
class Window(QWidget):
    def __init__(self,cmd,args):
        super().__init__();self.setObjectName('main');self.resize(min(1260,QApplication.primaryScreen().availableGeometry().width()-20),min(760,QApplication.primaryScreen().availableGeometry().height()-65));self.setWindowTitle('考勤报表 2.7')
        self.systemState=timerStatus();self.pendingInstall=None
        self.setWindowIcon(QIcon.fromTheme('application-pdf'))
        self.data={};self.buffer=bytearray();self.items=[];self.index=0;self.busy=False
        l=QVBoxLayout(self);l.setContentsMargins(22,18,22,16);l.setSpacing(13)
        self.scheduleLabel=label('')
        self.dirty={};self.saving=None;self.deferred=None;self.closeAfterNotes=False
        self.autoPending=False;self.warming=False;self.dateTimer=QTimer(self)
        self.dateTimer.setSingleShot(True);self.dateTimer.timeout.connect(self.autoPreview)
        self.remarkTimer=QTimer(self);self.remarkTimer.setSingleShot(True)
        self.remarkTimer.timeout.connect(self.flushNotes)
        self.syncLabel=label('尚未同步')
        self.syncTimer=QTimer(self);self.syncTimer.setInterval(550)
        self.syncTimer.timeout.connect(self.pollSync)
        self.syncButton=button('同步最新',self.refresh)
        self.syncButton.setToolTip('立即从数据库同步并刷新当前日期范围。同步后 30 分钟内切换日期直接读本机。')
        box(l,label('考勤报表','title'),self.scheduleLabel,None,self.syncLabel,self.syncButton,button('设置',self.preferences),button('班次设置',self.settings),button('导出人员',self.roster),button('打开目录',self.folder))
        self.start=QDateEdit();self.end=QDateEdit()
        for w in (self.start,self.end):w.setDisplayFormat('yyyy-MM-dd');w.setCalendarPopup(True);w.setMinimumDate(QDate(2000,1,1))
        self.write=button('导出考勤表',lambda:self.ask('export'),True)
        self.summary=button('考勤统计',lambda:self.ask('stats'));self.raw=button('原始明细',lambda:self.ask('raw'))
        box(l,button('上周',self.week),button('补打至昨天',self.manual),self.start,QLabel('至'),self.end,None,self.raw,self.summary,self.write)
        self.cards=[label(s+'    —','metric') for s in ('应打卡','已打卡','缺卡','迟到','早退','额外打卡')]
        b=box(l,*self.cards)
        for i in range(6):b.setStretch(i,1)
        self.nameIDs=None
        self.filter=QComboBox();self.filter.addItems(['报表行','仅缺卡','迟到或早退','有额外打卡','只看工作日','含休息日空行'])
        self.filter.setToolTip('筛选只影响预览。选择「含休息日空行」可以单独安排某人出勤。')
        self.range=label('选择日期后自动预览')
        self.review=button('核对选中行',self.edit)
        box(l,self.filter,self.range,None,self.review)
        self.tabs=QTabWidget();l.addWidget(self.tabs,1)
        self.grid=table(['姓名','日期','星期']+TITLES+['打卡情况','额外打卡','备注'])
        self.stats=table(['姓名','应勤天','四卡齐全','全天无卡','应打卡','已打卡','缺卡','迟到次数','迟到分钟','早退次数','早退分钟','额外打卡','原始卡数'])
        for w,ws in [(self.grid,[105,109,61,86,86,86,86,150,157,220]),(self.stats,[118]+[87]*12)]:
            for i,size in enumerate(ws):w.setColumnWidth(i,size)
            w.horizontalHeader().setSectionsClickable(True)
            w.horizontalHeader().sectionClicked.connect(lambda col,table=w:self.pickNames(table) if col==0 else None)
            w.horizontalHeaderItem(0).setToolTip('按姓名或编号搜索，可多选。手动导出只包含筛选人员。')
        self.tabs.addTab(self.grid,'考勤登记');self.tabs.addTab(self.stats,'人员统计')
        self.note=label('双击一行即可核对打卡并填写备注。');self.note.setWordWrap(True);self.note.setMinimumWidth(480);self.page=label('');self.prev=button('上一页',lambda:self.move(-1));self.next=button('下一页',lambda:self.move(1))
        box(l,self.note,None,self.prev,self.page,self.next)
        self.grid.cellDoubleClicked.connect(lambda i,j:self.edit() if j!=9 else None)
        self.filter.currentIndexChanged.connect(self.reset)
        self.tabs.currentChanged.connect(self.reset)
        for w in (self.start,self.end):w.dateChanged.connect(self.onDate)
        self.proc=QProcess(self);self.proc.readyReadStandardOutput.connect(self.receive)
        self.proc.errorOccurred.connect(self.failed);self.proc.finished.connect(self.finished)
        self.privateTemp=QTemporaryDir()
        if self.privateTemp.isValid():
            env=QProcessEnvironment.systemEnvironment()
            env.insert('TMPDIR',self.privateTemp.path())
            self.proc.setProcessEnvironment(env)
        self.proc.start(cmd,['-desktop']+args);self.ask('init',Warm=True)
    def onDate(self,*_):
        self.check()
        self.autoPending=True
        self.dateTimer.start(350)
    def autoPreview(self):
        if not self.autoPending:return
        if self.warming:return
        setup=self.data.get('Config',{}).get('Setup',{})
        if not (setup.get('Local') or setup.get('Server')):
            self.autoPending=False
            self.note.setText('请先打开「设置」选择本地数据库或填写 SMB 共享信息。')
            return
        if self.busy or self.saving or self.pendingInstall or QApplication.activeModalWidget():
            self.dateTimer.start(180);return
        if self.start.date().daysTo(self.end.date()) not in range(366):
            self.range.setText('请选择先后正确、最多 366 天的日期范围')
            return
        self.autoPending=False
        if self.data.get('Report') and (self.start.text(),self.end.text())==(self.data['Start'],self.data['End']):return
        self.preview()
    def changeNote(self,r,value):
        r['Edit']['Reason']=value
        self.dirty[r['Key']]=value
        self.note.setText('正在编辑备注，回车或移开光标即可保存。')
        self.remarkTimer.start(650)
    def flushNotes(self):
        self.remarkTimer.stop()
        if self.saving or self.busy or not self.dirty:return
        key=next(iter(self.dirty));value=self.dirty[key]
        self.saving=(key,value)
        request=dict(Action='remark',Key=key,Edit={'Reason':value},Revision=self.data['Revision'])
        self.proc.write((json.dumps(request,ensure_ascii=False)+'\n').encode('utf-8'))
    def noteSaved(self,r):
        key,value=self.saving;self.saving=None
        if r['Error']:
            wantedClose=self.closeAfterNotes
            self.deferred=None;self.closeAfterNotes=False
            if self.pendingInstall:
                self.pendingInstall.installing=False;self.pendingInstall=None
            self.note.setText('备注未保存，'+r['Error']+'。请先保留输入的内容。')
            self.remarkTimer.stop()
            if wantedClose:
                result=QMessageBox.warning(self,'备注未保存',r['Error']+'\n是否放弃未保存的备注并关闭？',QMessageBox.Discard|QMessageBox.Cancel,QMessageBox.Cancel)
                if result==QMessageBox.Discard:
                    self.dirty.clear();QTimer.singleShot(0,self.close)
            return
        self.data['Revision']=r['Revision']
        if self.dirty.get(key)==value:self.dirty.pop(key,None)
        if self.dirty:
            self.flushNotes();return
        self.note.setText('备注已保存。单击黄色备注格可直接填写。')
        if self.closeAfterNotes:
            self.closeAfterNotes=False;QTimer.singleShot(0,self.close)
        elif self.deferred:
            action,fields=self.deferred;self.deferred=None
            self.ask(action,**fields)
    def refresh(self):
        self.dateTimer.stop();self.autoPending=False
        self.ask('preview',Start=self.start.text(),End=self.end.text(),Refresh=True)
    def pollSync(self):
        if not self.busy and not self.saving and not getattr(self,'closing',False):
            self.proc.write(b'{"Action":"syncstate"}\n')
    def syncStatus(self,reply):
        self.warming=reply.get('Syncing',False)
        t=reply.get('Synced','')
        if reply.get('Syncing'):
            self.syncLabel.setText('后台同步中…')
            if not self.syncTimer.isActive():self.syncTimer.start()
        else:
            self.syncTimer.stop()
            self.syncLabel.setText(('同步失败 · ' if reply.get('SyncError') else '')+('同步于 '+t if t else '尚未同步'))
        if reply.get('Polling') and not self.warming and self.autoPending:
            if reply.get('SyncError'):
                self.autoPending=False;self.dateTimer.stop()
                self.note.setText('同步失败，请核对数据库设置后点「同步最新」。'+reply['SyncError'][:120])
            else:self.dateTimer.start(0)
        self.syncButton.setEnabled(not reply.get('Syncing'))
        self.syncLabel.setToolTip(reply.get('SyncError') or '当前会话复用 30 分钟，跨日后重新读取。定时导出始终读取最新数据。')
    def failed(self,*_):
        if not getattr(self,'closing',False):QMessageBox.critical(self,'程序错误',self.proc.errorString())
    def finished(self,*_):
        if not getattr(self,'closing',False):QMessageBox.critical(self,'后台程序已退出',bytes(self.proc.readAllStandardError()).decode('utf8','replace')[-800:] or '请重启应用。')
    def closeEvent(self,event):
        if self.dirty or self.saving:
            event.ignore();self.closeAfterNotes=True;self.flushNotes();return
        self.closing=True;self.dateTimer.stop();self.syncTimer.stop();self.proc.closeWriteChannel()
        if not self.proc.waitForFinished(500):
            self.proc.terminate()
            if not self.proc.waitForFinished(500):self.proc.kill();self.proc.waitForFinished(500)
        if self.privateTemp.isValid():self.privateTemp.remove()
        event.accept()
    def ask(self,action,**fields):
        if self.busy:return
        if self.dirty or self.saving:
            if not self.deferred:self.deferred=(action,fields)
            self.flushNotes();return
        self.action=action;self.busy=True;self.setEnabled(False)
        if action=='settings':fields['Warm']=True
        if action in ('export','stats','raw') and self.nameIDs is not None:
            fields['Only']=sorted(self.nameIDs)
        if fields.get('Refresh'):self.note.setText('正在从数据库同步最新记录…')
        elif action in ('preview','roster'):self.note.setText('正在读取数据，首次同步可能需要一些时间…')
        else:self.note.setText('处理中…')
        fields.update(Action=action,Revision=self.data.get('Revision',0))
        self.proc.write((json.dumps(fields,ensure_ascii=False)+'\n').encode('utf8'))
    def showSchedule(self):
        n=self.data.get('Next')
        self.scheduleLabel.setText(('下次计划  '+n if self.systemState==RUNNING else self.systemState+' · 设置中安装') if n else '定时导出已关闭')
    def receive(self):
        self.buffer.extend(bytes(self.proc.readAllStandardOutput()))
        while b'\n' in self.buffer:
            row,_,self.buffer=self.buffer.partition(b'\n')
            reply=json.loads(row.decode('utf8'))
            if reply.get('NoteAck'):
                self.noteSaved(reply);continue
            if reply.get('Polling'):
                self.syncStatus(reply);continue
            self.received(reply)
    def received(self,reply):
        self.setEnabled(True);self.busy=False
        if self.action=='test':
            self.tester.result.setText(reply['Error'] or reply['Notice'])
            self.note.setText('连接测试完成。');self.pollSync();return
        pending=self.pendingInstall
        self.pendingInstall=None
        if reply['Error']:
            if pending:
                pending.installing=False;pending.tip.setText('设置保存失败，未安装任务。'+reply['Error']);return
            if self.action=='preview':self.autoPending=False;self.dateTimer.stop()
            self.pollSync()
            self.note.setText('操作未完成。原有预览仍为上次读取的数据。' if self.data.get('Report') else '操作未完成，请检查后重试。');QMessageBox.warning(self,'未完成',reply['Error'])
            if not self.data:self.close()
            return
        if self.action=='settings' and not reply.get('Report'):self.nameIDs=None
        if self.nameIDs is not None and reply.get('Report'):
            self.nameIDs.intersection_update(p['UID'] for p in reply['Report']['People'])
        self.data=reply;self.syncStatus(reply)
        self.showSchedule()
        if self.action=='init':
            for w in (self.start,self.end):w.setMaximumDate(QDate.fromString(reply['Yesterday'],'yyyy-MM-dd'))
            self.week()
        if self.action=='preview':self.index=0
        if self.action in ('settings','init') and not reply.get('Report'):
            self.autoPending=True;self.dateTimer.start(0)
        self.render()
        if self.action=='roster':
            self.select_people(reply['Staff']);return
        if self.action=="config":
            names=self.data['Config'].get('Include')
            self.note.setText(('已保存 %d 人。'%len(names) if names else '')+"新设置用于预览及之后的报表、补打。")
        if self.action=='settings':
            self.note.setText('设置已保存。已安装的定时任务约一分钟后同步，关机前请核对闹钟。')
        if reply.get('Notice'):self.note.setText(reply['Notice'])
        if pending:pending.authorize()
        if reply['Path']:
            msg=QMessageBox(self);msg.setWindowTitle('导出完成');msg.setTextFormat(Qt.PlainText);msg.setText('已保存到\n'+reply['Path'])
            op=msg.addButton('打开 PDF 打印',QMessageBox.AcceptRole);msg.addButton('关闭',QMessageBox.RejectRole);msg.exec_()
            if msg.clickedButton()==op:QDesktopServices.openUrl(QUrl.fromLocalFile(reply['Path']))
    def week(self):
        self.start.setDate(QDate.fromString(self.data['WeekStart'],'yyyy-MM-dd'));self.end.setDate(QDate.fromString(self.data['WeekEnd'],'yyyy-MM-dd'));self.onDate()
    def manual(self):
        if not self.data['ManualStart']:QMessageBox.information(self,'手动补打','已经导出到昨天，可另选起止日期。');return
        self.start.setDate(QDate.fromString(self.data['ManualStart'],'yyyy-MM-dd'));self.end.setDate(self.end.maximumDate());self.onDate()
    def preview(self):
        self.dateTimer.stop();self.autoPending=False
        self.ask('preview',Start=self.start.text(),End=self.end.text())
    def folder(self):
        try:os.makedirs(self.data['Out'],mode=0o700,exist_ok=True)
        except OSError as e:QMessageBox.warning(self,'目录不可用',str(e));return
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.data['Out']))
    def roster(self):
        self.ask('roster')
    def select_people(self,r):
        c=self.data['Config'].copy();dlg=Roster(self,r,c.get('Include'))
        if dlg.exec_():
            c['Include']=dlg.selected();self.ask('config',Config=c)
    def preferences(self):
        dlg=Preferences(self,self.data['Config']['Setup'])
        self.systemState=dlg.timerState.text();self.showSchedule()
        if dlg.exec_() and dlg.value()!=self.data['Config']['Setup']:self.ask('settings',Config={'Setup':dlg.value()})
    def settings(self):
        dlg=Rules(self,self.data['Config'])
        if dlg.exec_():self.ask('config',Config=dlg.value())
    def pickNames(self,table):
        report=self.data.get('Report')
        if not report or self.busy:return
        popup=NameFilter(self,report['People'],self.nameIDs)
        header=table.horizontalHeader()
        pos=header.mapToGlobal(header.rect().bottomLeft())
        pos.setX(pos.x()+header.sectionViewportPosition(0))
        area=QApplication.desktop().availableGeometry(header)
        popup.adjustSize()
        popup.resize(max(340,popup.width()),min(405,area.height()))
        pos.setX(max(area.left(),min(pos.x(),area.right()-popup.width())))
        pos.setY(max(area.top(),min(pos.y(),area.bottom()-popup.height())))
        popup.move(pos)
        if popup.exec_():
            self.nameIDs=popup.selection
            self.reset()
        popup.deleteLater()

    def edit(self):
        i=self.grid.currentRow()
        if i<0 or self.tabs.currentIndex()!=0 or not self.review.isEnabled():return
        r=self.items[self.index*100+i];dlg=Review(self,r)
        if dlg.exec_():self.ask('edit',Key=r['Key'],Edit=dlg.value())
    def check(self,*_):
        enabled=bool(self.data.get('Report')) and self.start.text()==self.data['Start'] and self.end.text()==self.data['End']
        self.grid.setEnabled(enabled)
        self.stats.setEnabled(enabled)
        enabled=enabled and (self.nameIDs is None or bool(self.nameIDs))
        self.write.setEnabled(enabled);self.summary.setEnabled(enabled);self.raw.setEnabled(enabled);self.review.setEnabled(enabled and not self.tabs.currentIndex() and bool(self.items))
        if self.data.get('Report'):
            if self.nameIDs is not None and not self.nameIDs:
                self.range.setText('筛选人员已不在名单中，请点击姓名表头重新选择。')
            else:
                self.range.setText('预览   '+self.data['Start']+' 至 '+self.data['End']+('' if enabled else '   ·   日期已改，等待刷新')+
                                   ('   ·   手动导出 %d 人'%len(self.nameIDs) if self.nameIDs else ''))
    def move(self,n):self.index+=n;self.render()
    def reset(self,*_):self.index=0;self.render()
    def render(self):
        r=self.data.get('Report');self.check()
        for table in (self.grid,self.stats):
            head=table.horizontalHeaderItem(0)
            head.setText('姓名  ▾' if self.nameIDs is None else '姓名 (%d) ▾'%len(self.nameIDs))
            head.setForeground(QColor('#096d64' if self.nameIDs is not None else '#1b3546'))
        if not r:
            self.grid.setRowCount(0);self.stats.setRowCount(0);self.items=[];self.range.setText('选择日期后自动预览')
            for card in self.cards:card.setText(card.text().split()[0]+'    —')
            self.prev.setEnabled(False);self.next.setEnabled(False);n=self.data.get('Config',{}).get('Include');self.note.setText(('已选 %d 人。'%len(n) if n else '默认全部人员。')+'点击「导出人员」调整名单，同步完成后自动显示报表。');return
        t=r['Total']
        if self.nameIDs is not None:
            people=[a for a in r['People'] if a['UID'] in self.nameIDs]
            t={k:sum(a[k] for a in people) for k in ('Days','Filled','Missing','Late','Early','Unused')}
        for w,k,v in zip(self.cards,['应打卡','已打卡','缺卡','迟到','早退','额外打卡'],[t['Days']*4,t['Filled'],t['Missing'],t['Late'],t['Early'],t['Unused']]):
            w.setText(k+'    '+str(v))
        stat=self.tabs.currentIndex()==1;self.filter.setEnabled(not stat)
        f=self.filter.currentIndex()
        def matches(a):
            if self.nameIDs is not None:
                uid=a['UID'] if stat else a['Key'].partition('|')[2]
                if uid not in self.nameIDs:return False
            if stat or f==5:return True
            if a['BlankRest'] and not a['Edit']['Reason'].strip():return False
            return [True,a['Missing'],a['Late']+a['Early'],a['Unused'],a['Work']][f]
        self.items=[a for a in r['People' if stat else 'Lines'] if matches(a)]
        pages=max(1,(len(self.items)+99)//100);self.index=max(0,min(self.index,pages-1))
        self.page.setText('%d / %d'%(self.index+1,pages));self.prev.setEnabled(self.index>0);self.next.setEnabled(self.index+1<pages)
        rows=self.items[self.index*100:(self.index+1)*100]
        w=self.stats if stat else self.grid;w.setRowCount(0);w.setRowCount(len(rows));w.setUpdatesEnabled(False)
        for i,a in enumerate(rows):
            if stat:
                values=[a['Name'],a['Days'],a['Full'],a['Absent'],a['Days']*4]+[a[k] for k in ('Filled','Missing','Late','LateMin','Early','EarlyMin','Unused','Count')]
                for j,v in enumerate(values):put(w,i,j,v)
            else:
                for j,v in enumerate([a['Name'],a['Date'],a['Week']]):put(w,i,j,v)
                for j,v in enumerate(a['Slots']):
                    if not a['Work']:put(w,i,j+3,'—','#edf1f4','#71828a')
                    elif not v:put(w,i,j+3,'缺卡','#fee8df','#a73b19')
                    else:put(w,i,j+3,v[:8])
                put(w,i,7,a['Status'])
                put(w,i,8,'  '.join(t[:8] for t in a['Other'] or []))
                note=QLineEdit(a['Edit']['Reason']);note.setObjectName('remark');note.setMaxLength(1024)
                note.setToolTip('单击输入，回车或移开光标保存')
                note.textEdited.connect(lambda value,record=a:self.changeNote(record,value))
                note.editingFinished.connect(self.flushNotes)
                w.setCellWidget(i,9,note)
        if rows:w.selectRow(0)
        w.setUpdatesEnabled(True);self.check()
        if not stat and not self.items and f==0 and (self.nameIDs is None or bool(self.nameIDs)):
            self.note.setText('所选日期无应勤人员、打卡或备注。')
        elif self.nameIDs is not None:self.note.setText('点击姓名表头调整筛选。考勤表、统计和明细只导出选中人员。')
        else:self.note.setText(r['Info']+'   单击黄色备注格直接填写，自动保存。')
if __name__=='__main__':
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    app=QApplication(sys.argv);app.setStyleSheet(CSS)
    desktopShortcut()
    w=Window(str(APPDIR/UNIT),[]);w.show();sys.exit(app.exec_())
