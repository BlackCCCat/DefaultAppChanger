import os
import sys
import re
import shutil
import logging
import plistlib
import subprocess
from pathlib import Path
from xml.parsers.expat import ExpatError


from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QGroupBox, QScrollArea,
    QComboBox, QCheckBox, QPushButton, QMessageBox, QGridLayout, QFileDialog,
    QFileIconProvider
)
from PyQt6.QtGui import QFont
from PyQt6.QtCore import Qt, QFileInfo, QSettings


APP_FOLDER = "/Applications"
SYSTEM_APP_FOLDER = "/System/Applications"

CATEGORIES = {
    "基础文本格式": sorted([".txt", ".csv", ".tsv", ".json", ".xml", ".yaml", ".yml", ".ini", ".conf", ".toml", ".log"]),
    "编程语言格式": sorted([
        ".c", ".cpp", ".h", ".hpp", ".java", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".html", ".css",
        ".php", ".rb", ".go", ".rs", ".swift", ".kt", ".kts", ".sh", ".bash", ".zsh", ".lua",
        ".sql", ".ddl", ".dml", ".r", ".R", ".m"
        ], key=str.lower),
    "标记语言格式": sorted([".md", ".rst", ".tex"]),
    "其他": sorted([".plist"])
}

pattern = r'(text|edit|code|note|studio|ide|vim|charm|emacs|cursor|markdown|zed)'

def get_appid(path):
    if path.suffix.lower() != ".app":
        return None
    try:
        with (path / "Contents/Info.plist").open("rb") as file:
            info = plistlib.load(file)
    except (OSError, ValueError, plistlib.InvalidFileException, ExpatError):
        return None
    appid = info.get("CFBundleIdentifier") if isinstance(info, dict) else None
    return appid.strip() if isinstance(appid, str) else None


def app_list():
    apps = {}
    for folder in (APP_FOLDER, SYSTEM_APP_FOLDER):
        for path in Path(folder).glob("*.app"):
            if path.name.startswith(".") or not re.search(pattern, path.name, re.IGNORECASE):
                continue
            appid = get_appid(path)
            if appid:
                apps.setdefault(appid, path)
    return apps


def duti(duti_app, appid, ext):
    return subprocess.run([duti_app, "-s", appid, ext, "all"]).returncode == 0


def modify(duti_app, appid, selected_items):
    failed = []
    for item in selected_items:
        if not duti(duti_app, appid, item):
            logging.error(f"无法将 {item} 的打开方式更改为 {appid}")
            failed.append(item)
        else:
            logging.info(f"{item} 的打开方式已更改为 {appid}")
    return failed


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("DefaultAppsChanger", "DefaultAppsChanger")
        self.auto_apps = app_list()
        self.manual_apps = {}
        for saved_path in self.settings.value("manualApps", [], type=list):
            path = Path(saved_path)
            appid = get_appid(path)
            if appid and appid not in self.auto_apps:
                self.manual_apps[appid] = path
        self.checkboxes = {}         # 子项: QCheckBox
        self.group_checkboxes = {}   # 类别: QCheckBox
        self.duti_app = self.check_duti()
        self.initUI()


    def initUI(self):
        self.setWindowTitle("Default Apps Changer")
        layout = QVBoxLayout()

        # 应用选择
        hbox = QHBoxLayout()
        hbox.addWidget(QLabel("应用选择："))
        self.app_list_cb = QComboBox()
        hbox.addWidget(self.app_list_cb, 1)
        add_button = QPushButton("添加应用…")
        add_button.clicked.connect(self.add_app)
        hbox.addWidget(add_button)
        self.remove_button = QPushButton("移除")
        self.remove_button.setToolTip("仅从列表移除手动添加的应用，不会卸载应用")
        self.remove_button.clicked.connect(self.remove_app)
        hbox.addWidget(self.remove_button)
        layout.addLayout(hbox)

        # 滚动区域
        scroll_area = QScrollArea()
        scroll_widget = QWidget()
        scroll_layout = QVBoxLayout()

        for category, items in CATEGORIES.items():
            group_box = QGroupBox()
            group_layout = QVBoxLayout()

            # 大类 checkbox
            group_cb = QCheckBox(category)
            group_cb.setFont(QFont("Arial", 12, QFont.Weight.Bold))
            group_cb.stateChanged.connect(self.make_toggle_category(category))
            self.group_checkboxes[category] = group_cb
            group_layout.addWidget(group_cb)

            # 子类 checkbox 网格
            grid = QGridLayout()
            for idx, item in enumerate(items):
                cb = QCheckBox(item)
                cb.setStyleSheet("padding-left: 20px;")  # 缩进
                cb.stateChanged.connect(self.update_apply_button_state)
                self.checkboxes[item] = cb
                row, col = divmod(idx, 3)  # 每行3个
                grid.addWidget(cb, row, col)
            group_layout.addLayout(grid)
            group_box.setLayout(group_layout)
            scroll_layout.addWidget(group_box)

        scroll_widget.setLayout(scroll_layout)
        scroll_area.setWidgetResizable(True)
        scroll_area.setWidget(scroll_widget)
        layout.addWidget(scroll_area)

        # 控制按钮
        button_layout = QHBoxLayout()
        self.selectAllButton = QPushButton("全选/取消")
        self.selectAllButton.clicked.connect(self.toggle_all)
        self.inverseButton = QPushButton("反选")
        self.inverseButton.clicked.connect(self.inverse_select)
        button_layout.addWidget(self.selectAllButton)
        button_layout.addWidget(self.inverseButton)
        layout.addLayout(button_layout)

        # 应用按钮
        self.applyButton = QPushButton("更改打开方式")
        self.applyButton.setEnabled(False)
        self.applyButton.clicked.connect(self.apply)
        layout.addWidget(self.applyButton)

        self.setLayout(layout)
        self.app_list_cb.currentIndexChanged.connect(self.update_app_buttons)
        self.refresh_apps()

    def refresh_apps(self, selected_id="com.apple.TextEdit"):
        apps = {**self.auto_apps, **self.manual_apps}
        icons = QFileIconProvider()
        combo = self.app_list_cb
        combo.clear()
        for appid, path in sorted(apps.items(), key=lambda item: item[1].name.casefold()):
            label = path.name
            if combo.findText(label) >= 0:
                label = f"{label} ({appid})"
            combo.addItem(icons.icon(QFileInfo(str(path))), label, appid)
            combo.setItemData(combo.count() - 1, str(path), Qt.ItemDataRole.ToolTipRole)
        index = combo.findData(selected_id)
        if index >= 0:
            combo.setCurrentIndex(index)
        self.update_app_buttons()

    def update_app_buttons(self):
        self.remove_button.setEnabled(self.app_list_cb.currentData() in self.manual_apps)
        self.update_apply_button_state()

    def save_manual_apps(self):
        self.settings.setValue("manualApps", [str(path) for path in self.manual_apps.values()])

    def add_app(self):
        filename, _ = QFileDialog.getOpenFileName(self, "添加应用", APP_FOLDER, "应用程序 (*.app)")
        if not filename:
            return
        path = Path(filename)
        appid = get_appid(path)
        if not appid:
            QMessageBox.warning(self, "无法添加", "无法读取应用标识，请选择有效的 .app 应用程序。")
            return
        if appid in self.auto_apps or self.manual_apps.get(appid) == path:
            self.app_list_cb.setCurrentIndex(self.app_list_cb.findData(appid))
            return
        self.manual_apps[appid] = path
        self.save_manual_apps()
        self.refresh_apps(appid)

    def remove_app(self):
        appid = self.app_list_cb.currentData()
        if appid in self.manual_apps:
            del self.manual_apps[appid]
            self.save_manual_apps()
            self.refresh_apps()

    def make_toggle_category(self, category):
        def toggle(state):
            is_checked = Qt.CheckState(state) == Qt.CheckState.Checked
            for item in CATEGORIES[category]:
                self.checkboxes[item].blockSignals(True)
                self.checkboxes[item].setChecked(is_checked)
                self.checkboxes[item].blockSignals(False)
            self.update_apply_button_state()
        return toggle

    def toggle_all(self):
        all_checked = all(cb.isChecked() for cb in self.checkboxes.values())
        for cb in self.checkboxes.values():
            cb.setChecked(not all_checked)

    def inverse_select(self):
        for cb in self.checkboxes.values():
            cb.setChecked(not cb.isChecked())

    def update_apply_button_state(self):
        any_checked = any(cb.isChecked() for cb in self.checkboxes.values())
        self.applyButton.setEnabled(any_checked and self.app_list_cb.currentIndex() >= 0)

    def check_duti(self):
        is_bundled = hasattr(sys, '_MEIPASS')
        if is_bundled:
            base_path = os.path.dirname(sys.executable)
            duti_app = os.path.join(base_path, '../Resources/resources/duti')
            # duti_app = '/opt/homebrew/bin/duti'
        else:
            duti_app = os.path.join(os.path.dirname(__file__), 'resources', 'duti')
            if not os.path.exists(duti_app):
                duti_app = shutil.which('duti')

        if not duti_app or not os.path.exists(duti_app):
            QMessageBox.information(self, "错误", "duti 命令未找到，请安装 duti： \n brew install duti")
            sys.exit(1)

        return duti_app



    def apply(self):
        appid = self.app_list_cb.currentData()
        path = self.manual_apps.get(appid) or self.auto_apps.get(appid)
        if not path or get_appid(path) != appid:
            QMessageBox.warning(self, "应用不可用", "所选应用已移动或无法读取，请重新选择应用。")
            return
        selected_types = [name for name, cb in self.checkboxes.items() if cb.isChecked()]
        failed = modify(self.duti_app, appid, selected_types)
        if not failed:
            QMessageBox.information(self, "成功", "所有类型设置成功！")
        else:
            QMessageBox.warning(self, "失败", f"以下类型设置失败：\n" + "\n".join(failed))


if __name__ == '__main__':
    import sys
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
