from __future__ import annotations

from PySide6.QtCore import QThreadPool, QTimer
from PySide6.QtWidgets import QListWidget, QMainWindow, QStackedWidget, QScrollArea

from desktop.workers import Worker
from desktop.widgets.workspace import Workspace
from desktop.zh_cn import install_qt_chinese

from desktop.settings import RuntimeLLMConfig, load_settings
from desktop.widgets.ai_assistant import AIAssistantPage
from desktop.widgets.batch_analysis import BatchAnalysisPage
from desktop.widgets.settings_page import SettingsPage
from desktop.widgets.single_analysis import SingleAnalysisPage
from desktop.widgets.mutation import MutationPage
from desktop.widgets.literature import LiteraturePage
from desktop.widgets.protein_engineering import ProteinEngineeringPage
from desktop.widgets.research_workflow import ResearchWorkflowPage


class WorkbenchStack(QStackedWidget):
    """Let only the visible page determine the scroll range."""

    def sizeHint(self):
        current = self.currentWidget()
        if current is not None:
            return current.sizeHint()
        return super().sizeHint()

    def minimumSizeHint(self):
        current = self.currentWidget()
        if current is not None:
            return current.minimumSizeHint()
        return super().minimumSizeHint()

    def heightForWidth(self, width):
        current = self.currentWidget()
        if current is not None:
            return current.heightForWidth(width)
        return super().heightForWidth(width)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        from PySide6.QtWidgets import QApplication
        install_qt_chinese(QApplication.instance())
        self.setWindowTitle("抗体 AI 科研助手 — 桌面工作台"); self.resize(1180, 750); self._config = load_settings()
        self.nav = QListWidget(); self.nav.addItems(["单条分析", "批量分析", "突变", "文献", "AI 助手", "设置"]); self.stack = WorkbenchStack(); self.single = SingleAnalysisPage(open_mutation=self._open_mutation, open_literature=self._open_literature, research_state_getter=self._research_state_for_single, config_getter=lambda: self._config); self.mutation = MutationPage(open_literature=self._open_literature, on_state_changed=self.single.notify_external_evidence_changed); self.stack.addWidget(self.single); self.stack.addWidget(BatchAnalysisPage(open_single=self._open_single, open_mutation=self._open_mutation)); self.stack.addWidget(self.mutation)
        self.literature = LiteraturePage(); self.literature.set_open_ai(self._open_ai_evidence); self.literature.set_summary_changed_callback(self.single.notify_external_evidence_changed); self.stack.addWidget(self.literature)
        self.settings = SettingsPage(); self._config = self.settings.config(); self.ai = AIAssistantPage(lambda: self._config); self.stack.addWidget(self.ai); self.stack.addWidget(self.settings); self.settings.config_applied.connect(self._set_config); self.settings.config_applied.connect(self.single.notify_config_changed); self.nav.currentRowChanged.connect(self.stack.setCurrentIndex); self.nav.setCurrentRow(0)
        self.protein_engineering = ProteinEngineeringPage()
        self.stack.addWidget(self.protein_engineering)
        self.nav.addItem("蛋白质工程")
        self.research_workflow = ResearchWorkflowPage(self.nav.setCurrentRow, sequence_getter=self.single.case_sequence_snapshot)
        self.single.case_sequence_invalidated.connect(self.research_workflow.case.invalidate_sequence)
        self.stack.addWidget(self.research_workflow)
        self.nav.addItem("科研工作流")
        from desktop.version import PRODUCT_NAME, PRODUCT_NAME_ZH
        self.setWindowTitle(PRODUCT_NAME + " — " + PRODUCT_NAME_ZH + "（抗体与蛋白质工程）")
        from desktop.version import project_version
        self.setWindowTitle(self.windowTitle() + " — " + project_version() + " 候选版")
        self.settings.ml_deployment.deployment_changed.connect(self.single.notify_deployment_changed)
        self.settings.ml_deployment.deployment_changed.connect(self.mutation.notify_deployment_changed)
        self.content_scroll = QScrollArea()
        self.content_scroll.setWidgetResizable(True)
        self.content_scroll.setWidget(self.stack)
        self.stack.currentChanged.connect(lambda _: self.stack.updateGeometry())
        self.nav.currentRowChanged.connect(self._reset_scroll)
        self.research_workflow.tabs.currentChanged.connect(self._reset_scroll)
        self.workspace = Workspace(self)
        self.setCentralWidget(self.workspace)
        self._shutdown_pool = QThreadPool.globalInstance()
        self._shutdown_requested = False
        self._shutdown_timer = QTimer(self)
        self._shutdown_timer.setInterval(100)
        self._shutdown_timer.timeout.connect(self._check_shutdown)

    def _reset_scroll(self, *_):
        self.content_scroll.verticalScrollBar().setValue(0)
        self.content_scroll.horizontalScrollBar().setValue(0)

    def closeEvent(self, event):
        workflow = getattr(self, "research_workflow", None)
        if (not self._shutdown_requested and self.isVisible() and workflow is not None
                and not workflow.case.files.confirm_discard()):
            event.ignore()
            return
        if not self._shutdown_requested:
            self._shutdown_requested = True
            Worker.cancel_all()
            self._shutdown_pool.clear()
        if self._shutdown_pool.activeThreadCount():
            event.ignore()
            self.setEnabled(False)
            self.statusBar().showMessage("正在关闭：已取消排队任务，等待正在运行的操作完成…")
            self._shutdown_timer.start()
        else:
            self._shutdown_timer.stop()
            event.accept()

    def _check_shutdown(self):
        if self._shutdown_pool.activeThreadCount() == 0:
            self._shutdown_timer.stop()
            self.close()
    def _set_config(self, config: RuntimeLLMConfig): self._config = config
    def _research_state_for_single(self):
        state = dict(self.mutation.get_research_summary_state())
        selected = getattr(self.literature, "_selected", None)
        state["literature_evidence"] = [selected] if selected is not None else []
        return state
    def _open_single(self, antibody_id, sequence, vl_sequence=None):
        self.single.set_input(antibody_id, sequence, analyze=True, vl_sequence=vl_sequence)
        self.nav.setCurrentRow(0)
    def _open_mutation(self, antibody_id, sequence, chain="Unspecified", vl_sequence=None):
        if vl_sequence is not None:
            self.mutation.load_sequence(antibody_id, sequence, chain, vh_sequence=sequence, vl_sequence=vl_sequence)
        else:
            self.mutation.load_sequence(antibody_id, sequence, chain)
        self.nav.setCurrentRow(2)
    def _open_literature(self, context):
        self.literature.load_context(context); self.nav.setCurrentRow(3)
    def _open_ai_evidence(self, context):
        self.ai.load_evidence_context(context); self.nav.setCurrentRow(4)
