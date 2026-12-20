"""Windows UI Automation. Keep all COM objects confined to the worker."""
import time
from dataclasses import replace
from . import win
from .protocol import Changed, Element, Frame

ROLES = ("Button", "CheckBox", "ComboBox", "Edit", "Hyperlink", "ListItem", "MenuItem",
         "RadioButton", "TabItem", "Text", "TreeItem", "Document", "SplitButton", "DataItem", "Slider")
PROPERTIES = ("ControlType", "IsOffscreen", "IsPassword", "Name", "BoundingRectangle", "IsEnabled")


class Desktop:
    def __init__(self):
        self.first = True

    def __enter__(self):
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        try:
            self.dll = dll = comtypes.client.GetModule("UIAutomationCore.dll")
            self.uia = comtypes.client.CreateObject(dll.CUIAutomation, interface=dll.IUIAutomation)
            self.roles = {getattr(dll, "UIA_"+r+"ControlTypeId"): r for r in ROLES}
            self.walker = self.uia.ControlViewWalker
            self.cache = self.uia.CreateCacheRequest()
            for prop in PROPERTIES:
                self.cache.AddProperty(getattr(dll, "UIA_"+prop+"PropertyId"))
            return self
        except Exception:
            self.__exit__()
            raise

    def __exit__(self, *exc):
        import comtypes
        self.cache = self.walker = self.uia = None
        comtypes.CoUninitialize()

    def activate(self, w, guard):
        guard()
        win.require(w, active=False)
        if win.minimized(w.handle):
            win.show(w.handle, 9)
        if win.foreground() != w.handle:
            win.activate(w.handle)
        for _ in range(24):
            guard()
            if win.foreground() == w.handle:
                time.sleep(.15)
                return
            time.sleep(.05)
        raise Changed("Windows ждёт ручного переключения. Выберите " + w.label() + " и нажмите F8.")

    def focus(self):
        node = self.uia.GetFocusedElement()
        if not node or node.CurrentIsPassword:
            raise Changed("Нет доступного фокуса или выбрано поле пароля")
        role = self.roles.get(node.CurrentControlType, "Other")
        return node, role + "/" + (node.CurrentName or "")[:72], tuple(node.GetRuntimeId())

    def elements(self, hwnd, box, guard):
        """Bound traversal, collect properties in one cross-process call per node."""
        root = self.uia.ElementFromHandle(hwnd)
        stack = [(root, True)]
        result = []
        l, t, r, b = box
        for _ in range(320):
            guard()
            if not stack or len(result) >= 72:
                break
            parent, child = stack.pop()
            method = (self.walker.GetFirstChildElementBuildCache if child
                      else self.walker.GetNextSiblingElementBuildCache)
            el = method(parent, self.cache)
            if not el:
                continue
            stack.append((el, False))
            if el.CachedIsPassword:
                if not el.CachedIsOffscreen:
                    raise Changed("В окне найдено поле пароля. Закройте его и продолжите.")
                continue
            stack.append((el, True))
            role = self.roles.get(el.CachedControlType)
            if not role or el.CachedIsOffscreen or not el.CachedIsEnabled:
                continue
            rect = el.CachedBoundingRectangle
            x, y = (rect.left+rect.right)//2, (rect.top+rect.bottom)//2
            name = " ".join((el.CachedName or "").split())[:84]
            if (name or role in {"Edit", "Document"}) and l <= x < r and t <= y < b:
                result.append(Element(role, name or role, x, y))
        return tuple(result)

    def editor_text(self, node, focus):
        if focus.split("/", 1)[0] not in {"Edit", "Document"}:
            return ""
        try:
            pattern = node.GetCurrentPattern(self.dll.UIA_TextPatternId)
            if pattern:
                doc = pattern.QueryInterface(self.dll.IUIAutomationTextPattern).DocumentRange
                content = doc.GetText(800)
                if content:
                    return content[:800]
        except (OSError, ValueError):
            pass
        # The classic Win32 EDIT provider may expose ValuePattern only.
        if not node.CurrentIsPassword:
            try:
                value = node.GetCurrentPropertyValue(self.dll.UIA_ValueValuePropertyId)
                if isinstance(value, str):
                    return value[:800]
            except (OSError, ValueError):
                pass
        return ""

    def observe(self, w, vision, guard):
        if self.first:
            self.first = False
            self.activate(w, guard)
        latest = win.require(w)
        box = win.bounds(w.handle)
        start = win.cursor()
        node, focus, identity = self.focus()
        controls = self.elements(w.handle, box, guard)
        text = self.editor_text(node, focus)
        guard()
        jpeg = win.capture(w.handle, box, vision) if vision else b""
        if win.require(w) != latest or win.bounds(w.handle) != box:
            raise Changed("Окно изменилось при чтении")
        # Update the title without changing the user-selected handle or index.
        return Frame(replace(w, title=latest.title), box, focus, controls, text, jpeg, start, identity)

    def verify(self, frame, action, guard):
        guard()
        w = frame.window
        if win.require(w) != w or win.bounds(w.handle) != frame.box:
            raise Changed("Заголовок или размер окна изменился. Нужен свежий кадр.")
        if win.cursor() != frame.cursor:
            raise Changed("Вы переместили мышь. Нажмите F8 для продолжения.")
        node, focus, identity = self.focus()
        if identity != frame.identity or focus != frame.focus or self.editor_text(node, focus) != frame.text:
            raise Changed("Фокус или текст изменился. Прежняя команда отменена.")
        if action.target:
            controls = self.elements(w.handle, frame.box, guard)
            if frame.controls[action.target-1] not in controls:
                raise Changed("Элемент изменился. Нужен свежий кадр.")
        if action.x is not None:
            from io import BytesIO
            from PIL import Image, ImageChops, ImageStat
            first = Image.open(BytesIO(frame.jpeg))
            next_image = Image.open(BytesIO(win.capture(w.handle, frame.box, max(first.size))))
            x = round((first.width-1)*action.x/1000)
            y = round((first.height-1)*action.y/1000)
            region = (x-20, y-20, x+21, y+21)
            diff = ImageChops.difference(first.crop(region), next_image.crop(region))
            if max(ImageStat.Stat(diff).mean) > 4:
                raise Changed("Изображение в точке изменилось. Нужен свежий кадр.")
        if frame.point(action):
            win.require_point(w, frame.point(action))
        guard()

    def perform(self, frame, action, guard):
        w = frame.window

        def check():
            win.ensure_idle()
            win.require(w)
            if win.bounds(w.handle) != frame.box:
                raise Changed("Окно переместилось")
            guard()

        if action.op in {"click", "double", "scroll"}:
            l, t, r, b = frame.box
            point = frame.point(action) or ((l+r)//2, (t+b)//2)
            win.mouse(w, point, action, check)
        elif action.op in {"type", "key"}:
            def keyboard_check():
                if self.focus()[2] != frame.identity or win.cursor() != frame.cursor:
                    raise Changed("Ввод прерван из-за изменения фокуса или движения мыши")
                check()

            if action.op == "type":
                win.type_text(action.text, keyboard_check)
            else:
                keyboard_check()
                win.press(action.key)
        else:
            raise RuntimeError("Действие недоступно")
