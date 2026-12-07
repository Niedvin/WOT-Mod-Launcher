package {
    import flash.display.DisplayObject;
    import flash.display.DisplayObjectContainer;
    import flash.display.Shape;
    import flash.display.Sprite;
    import flash.events.Event;
    import flash.events.FocusEvent;
    import flash.events.KeyboardEvent;
    import flash.events.MouseEvent;
    import flash.geom.Point;
    import flash.geom.Rectangle;
    import flash.text.TextField;
    import flash.text.TextFieldType;
    import flash.text.TextFormat;
    import flash.text.TextFormatAlign;
    import flash.ui.Keyboard;

    public class AudioMixerMount extends Sprite {
        private static const PANEL_WIDTH:int = 566;
        private static const ROW_HEIGHT:int = 38;
        private static const ROWS_VISIBLE:int = 6;

        private var host:Object;
        private var form:DisplayObjectContainer;
        private var sections:Array = [];
        private var buttons:Sprite;
        private var panel:Sprite;
        private var current:Object;
        private var anchor:DisplayObject;
        private var search:TextField;
        private var searchHint:TextField;
        private var formBounds:Rectangle;
        private var visibleRows:Array = [];
        private var tracksById:Object = {};
        private var offset:int;
        private var mapId:String = "";
        private var mapOffset:int;

        public static function attach(window:Object):void {
            new AudioMixerMount(window);
        }

        public static function setNativeRanges(form:Object):void {
            form.guiVolumeSlider.maximum = 125;
            form.vehiclesVolumeSlider.maximum = 125;
            form.voiceNotificationVolumeSlider.maximum = 125;
            form.effectsVolumeSlider.maximum = 125;
            form.ambientVolumeSlider.maximum = 125;
            form.musicVolumeSlider.maximum = 150;
            form.musicHangarSlider.maximum = 150;
        }

        public function AudioMixerMount(window:Object = null) {
            if (window == null) return;
            host = window;
            host.uaAudioMixerData = receive;
            host.addEventListener(Event.ENTER_FRAME, sync, false, 0, true);
        }

        private function receive(data:Array):void {
            var currentId:String = current == null ? "" : current.id;
            sections = data;
            for each (var section:Object in sections) {
                if (section.id == currentId) current = section;
            }
            if (panel != null && current != null) filterRows();
        }

        private function sync(event:Event):void {
            var page:Object = host.view ? host.view.currentView : null;
            var candidate:DisplayObjectContainer =
                page && "commonForm" in page ? page.commonForm as DisplayObjectContainer : null;
            if (candidate != form) {
                closePanel();
                if (buttons != null && buttons.parent != null) buttons.parent.removeChild(buttons);
                buttons = null;
                form = candidate;
            }
            if (form != null && buttons == null && sections.length > 0) mount();
        }

        private function mount():void {
            formBounds = form.getBounds(form);
            buttons = new Sprite();
            form.addChild(buttons);
            var page:Object = form;
            for each (var section:Object in sections) {
                if (!(section.control in page) || !page[section.control]) continue;
                var value:DisplayObject = page[section.control] as DisplayObject;
                if (value == null || value.parent == null) continue;
                var bounds:Rectangle = value.getBounds(form);
                var button:Sprite = command("", 21, 20, onSection(section.id));
                button.name = section.id;
                var arrow:Shape = new Shape();
                arrow.graphics.lineStyle(1.5, 0xE9E2BF);
                arrow.graphics.moveTo(6, 8);
                arrow.graphics.lineTo(10.5, 12);
                arrow.graphics.lineTo(15, 8);
                button.addChild(arrow);
                button.x = bounds.x - 25;
                button.y = bounds.y + (bounds.height - 20) / 2;
                buttons.addChild(button);
            }
        }

        private function onSection(id:String):Function {
            return function(event:MouseEvent):void {
                event.stopPropagation();
                if (current != null && current.id == id) {
                    closePanel();
                    return;
                }
                closePanel();
                for each (var section:Object in sections) {
                    if (section.id == id) current = section;
                }
                if (current == null) return;
                anchor = event.currentTarget as DisplayObject;
                offset = 0;
                panel = new Sprite();
                panel.addEventListener(MouseEvent.MOUSE_WHEEL, onWheel);
                form.addChild(panel);
                if (current.maps || current.rows.length > ROWS_VISIBLE) {
                    search = text("", 13, 35, PANEL_WIDTH - 26, 23, 13, 0xE9E2BF);
                    search.type = TextFieldType.INPUT;
                    search.selectable = search.mouseEnabled = search.background = search.border = true;
                    search.backgroundColor = 0x24221D;
                    search.borderColor = 0x6E6650;
                    search.addEventListener(Event.CHANGE, filterRows);
                    search.addEventListener(FocusEvent.FOCUS_IN, updateHint);
                    search.addEventListener(FocusEvent.FOCUS_OUT, updateHint);
                    panel.addChild(search);
                    searchHint = text(current.maps ? "Пошук карти" : "Пошук треку", 17, 35,
                                      PANEL_WIDTH - 34, 23, 13, 0xAFA88F);
                    panel.addChild(searchHint);
                }
                filterRows();
            };
        }

        private function closePanel():void {
            if (panel != null && panel.parent != null) panel.parent.removeChild(panel);
            panel = null;
            search = null;
            searchHint = null;
            current = null;
            anchor = null;
            mapId = "";
            mapOffset = 0;
        }

        private function selectedMap():Object {
            if (!mapId || !current.maps) return null;
            for each (var arena:Object in current.maps) {
                if (arena.id == mapId) return arena;
            }
            return null;
        }

        private function filterRows(event:Event = null):void {
            visibleRows = [];
            var arena:Object = selectedMap();
            var candidates:Array = arena ? arena.tracks : (current.maps || current.rows);
            if (search != null) search.visible = (arena == null);
            var query:String = search != null && search.visible ? search.text.toLowerCase() : "";
            for each (var row:Object in candidates) {
                if (row.label.toLowerCase().indexOf(query) >= 0) visibleRows.push(row);
            }
            tracksById = {};
            for each (var track:Object in current.rows) tracksById[track.id] = track;
            offset = event == null ? Math.min(offset, Math.max(0, visibleRows.length - ROWS_VISIBLE)) : 0;
            updateHint();
            drawPanel();
        }

        private function updateHint(event:Event = null):void {
            if (searchHint != null) {
                searchHint.visible = search.visible && !search.text && (search.stage == null || search.stage.focus != search);
            }
        }

        private function drawPanel():void {
            for (var child:int = panel.numChildren - 1; child >= 0; child--) {
                var item:DisplayObject = panel.getChildAt(child);
                if (item != search && item != searchHint) panel.removeChildAt(child);
            }
            var count:int = Math.min(ROWS_VISIBLE, visibleRows.length);
            var arena:Object = selectedMap();
            var top:int = search != null && search.visible ? 64 : 41;
            var height:int = top + 30 + Math.max(count, 1) * ROW_HEIGHT;
            var bounds:Rectangle = anchor.getBounds(form);
            panel.x = Math.max(0, bounds.right - PANEL_WIDTH);
            panel.y = Math.max(0, Math.min(bounds.bottom + 3, formBounds.bottom - height));
            panel.graphics.clear();
            panel.graphics.lineStyle(1, 0x6E6650);
            panel.graphics.beginFill(0x1C1B18, 0.99);
            panel.graphics.drawRect(0, 0, PANEL_WIDTH, height);
            panel.graphics.endFill();
            panel.addChild(text(arena ? arena.label : current.label, arena ? 108 : 13, 9, 420, 22, 15, 0xE9E2BF, true));
            if (arena) {
                var back:Sprite = command("\u2039 Карти", 82, 24, function(event:MouseEvent):void {
                    mapId = "";
                    offset = mapOffset;
                    filterRows();
                });
                back.name = "backToMaps";
                back.x = 13;
                back.y = 8;
                panel.addChild(back);
            }
            var close:Sprite = command("\u00D7", 24, 23, function(event:MouseEvent):void { closePanel(); });
            close.x = PANEL_WIDTH - 33;
            close.y = 7;
            panel.addChild(close);
            for (var index:int = 0; index < count; index++) {
                var row:Object = visibleRows[offset + index];
                var y:int = top + index * ROW_HEIGHT;
                if (arena) addRow(tracksById[row.id], row.label, y);
                else if (current.maps) addMap(row, y);
                else addRow(row, row.label, y);
            }
            if (!count) panel.addChild(text("Немає збігів", 13, top, 340, 23, 13, 0xD8D2BB));
            if (visibleRows.length > count) {
                var previous:Sprite = command("\u2039", 26, 20, function(event:MouseEvent):void { page(-count); });
                var next:Sprite = command("\u203A", 26, 20, function(event:MouseEvent):void { page(count); });
                previous.x = PANEL_WIDTH - 65;
                next.x = PANEL_WIDTH - 36;
                previous.y = next.y = height - 25;
                previous.alpha = offset > 0 ? 1 : 0.35;
                next.alpha = offset < visibleRows.length - count ? 1 : 0.35;
                panel.addChild(previous);
                panel.addChild(next);
                panel.addChild(text((offset + 1) + "\u2013" + (offset + count) + " / " + visibleRows.length,
                                    13, height - 25, 150, 20, 12, 0xAFA88F));
            }
        }

        private function onWheel(event:MouseEvent):void {
            page(event.delta > 0 ? -1 : 1);
            event.stopImmediatePropagation();
        }

        private function page(delta:int):void {
            var next:int = Math.max(0, Math.min(visibleRows.length - ROWS_VISIBLE, offset + delta));
            if (next == offset) return;
            offset = next;
            drawPanel();
        }

        private function addMap(arena:Object, y:int):void {
            var item:Sprite = command("", PANEL_WIDTH - 26, ROW_HEIGHT - 6, function(event:MouseEvent):void {
                mapOffset = offset;
                mapId = arena.id;
                offset = 0;
                filterRows();
            });
            item.name = arena.id;
            item.addChild(text(arena.label, 12, 6, PANEL_WIDTH - 91, 24, 14, 0xE9E2BF));
            item.addChild(text("\u203A", PANEL_WIDTH - 51, 4, 18, 25, 17, 0xD8D2BB));
            item.x = 13;
            item.y = y;
            panel.addChild(item);
        }

        private function addRow(row:Object, label:String, y:int):void {
            const trackWidth:int = 180;
            var bar:Sprite = new Sprite();
            var value:TextField = text("", 422, y + 3, 46, 27, 14, 0xE9E2BF);
            var valueFormat:TextFormat = value.defaultTextFormat;
            valueFormat.align = TextFormatAlign.CENTER;
            value.defaultTextFormat = valueFormat;
            value.name = row.id + "_value";
            value.type = TextFieldType.INPUT;
            value.restrict = "0-9";
            value.maxChars = 3;
            value.selectable = value.mouseEnabled = value.background = value.border = true;
            value.backgroundColor = 0x24221D;
            value.borderColor = 0x6E6650;
            panel.addChild(text(label, 13, y + 6, 167, 26, 14, 0xD8D2BB));
            panel.addChild(value);
            panel.addChild(text("%", 469, y + 6, 16, 25, 14, 0xAFA88F));
            bar.name = row.id;
            bar.x = 190;
            bar.y = y;
            bar.buttonMode = true;
            bar.tabEnabled = true;
            panel.addChild(bar);

            function paint():void {
                var thumb:Number = trackWidth * row.value / row.max;
                bar.graphics.clear();
                bar.graphics.beginFill(0x24221D);
                bar.graphics.drawRoundRect(-7, 0, trackWidth + 14, 33, 6);
                bar.graphics.endFill();
                bar.graphics.beginFill(0x423C31);
                bar.graphics.drawRect(0, 12, trackWidth, 9);
                bar.graphics.endFill();
                bar.graphics.beginFill(0xB68C51);
                bar.graphics.drawRect(0, 12, thumb, 9);
                bar.graphics.endFill();
                bar.graphics.beginFill(0xE1C084);
                bar.graphics.drawRoundRect(thumb - 7, 4, 14, 25, 4);
                bar.graphics.endFill();
                value.text = String(row.value);
            }
            function setValue(amount:int):void {
                amount = Math.max(0, Math.min(row.max, amount));
                if (amount == row.value) {
                    value.text = String(amount);
                    return;
                }
                row.value = amount;
                paint();
                host.onSettingsChange("uaAudioMixerChange", { id: row.id, value: amount });
                host.applyBtn.enabled = true;
            }
            function confirmValue(event:Event):void {
                setValue(value.text.length ? int(value.text) : row.value);
            }
            value.addEventListener(FocusEvent.FOCUS_IN, function(event:FocusEvent):void {
                value.setSelection(0, value.length);
            });
            value.addEventListener(FocusEvent.FOCUS_OUT, confirmValue);
            value.addEventListener(KeyboardEvent.KEY_DOWN, function(event:KeyboardEvent):void {
                if (event.keyCode == Keyboard.ENTER) confirmValue(event);
                else if (event.keyCode == Keyboard.ESCAPE) value.text = String(row.value);
                else return;
                event.stopImmediatePropagation();
                if (value.stage) value.stage.focus = bar;
            });
            var grabOffset:Number = 0;
            function drag(event:MouseEvent):void {
                var point:Point = bar.globalToLocal(new Point(event.stageX, event.stageY));
                setValue(Math.round((point.x - grabOffset) * row.max / trackWidth));
            }
            function stopDrag(event:Event):void {
                dragStage.removeEventListener(MouseEvent.MOUSE_MOVE, drag);
                dragStage.removeEventListener(MouseEvent.MOUSE_UP, stopDrag);
                bar.removeEventListener(Event.REMOVED_FROM_STAGE, stopDrag);
                dragStage = null;
            }
            var dragStage:Object;
            bar.addEventListener(MouseEvent.MOUSE_DOWN, function(event:MouseEvent):void {
                dragStage = bar.stage;
                bar.stage.focus = bar;
                var distance:Number = event.localX - trackWidth * row.value / row.max;
                grabOffset = Math.abs(distance) <= 7 ? distance : 0;
                dragStage.addEventListener(MouseEvent.MOUSE_MOVE, drag);
                dragStage.addEventListener(MouseEvent.MOUSE_UP, stopDrag);
                bar.addEventListener(Event.REMOVED_FROM_STAGE, stopDrag);
                drag(event);
            });
            bar.addEventListener(KeyboardEvent.KEY_DOWN, function(event:KeyboardEvent):void {
                if (event.keyCode == Keyboard.LEFT) setValue(row.value - 1);
                else if (event.keyCode == Keyboard.RIGHT) setValue(row.value + 1);
                else if (event.keyCode == Keyboard.HOME) setValue(0);
                else if (event.keyCode == Keyboard.END) setValue(row.max);
                else return;
                event.stopImmediatePropagation();
            });
            var decrement:Sprite = command("-", 31, 28, function(event:MouseEvent):void { setValue(row.value - 1); });
            decrement.name = row.id + "_minus";
            var increment:Sprite = command("+", 31, 28, function(event:MouseEvent):void { setValue(row.value + 1); });
            increment.name = row.id + "_plus";
            var reset:Sprite = command("100", 37, 28, function(event:MouseEvent):void { setValue(100); });
            decrement.x = 386;
            increment.x = 485;
            reset.x = 521;
            decrement.y = increment.y = reset.y = y + 3;
            panel.addChild(decrement);
            panel.addChild(increment);
            panel.addChild(reset);
            paint();
        }

        private function command(label:String, width:int, height:int, callback:Function):Sprite {
            var button:Sprite = new Sprite();
            button.graphics.lineStyle(1, 0x615949);
            button.graphics.beginFill(0x39352C);
            button.graphics.drawRect(0, 0, width, height);
            button.graphics.endFill();
            var caption:TextField = text(label, 0, (height - 19) / 2, width, 21, 13, 0xE9E2BF);
            var format:TextFormat = caption.defaultTextFormat;
            format.align = TextFormatAlign.CENTER;
            caption.setTextFormat(format);
            button.addChild(caption);
            button.mouseChildren = false;
            button.buttonMode = true;
            button.tabEnabled = true;
            button.addEventListener(MouseEvent.CLICK, callback);
            button.addEventListener(KeyboardEvent.KEY_DOWN, function(event:KeyboardEvent):void {
                if (event.keyCode != Keyboard.ENTER && event.keyCode != Keyboard.SPACE) return;
                button.dispatchEvent(new MouseEvent(MouseEvent.CLICK));
                event.stopImmediatePropagation();
            });
            return button;
        }

        private function text(value:String, x:Number, y:Number, width:Number, height:Number,
                              size:int, color:uint, bold:Boolean = false):TextField {
            var field:TextField = new TextField();
            field.defaultTextFormat = new TextFormat("$FieldFont", size, color, bold);
            field.text = value;
            field.width = width;
            field.height = height;
            field.x = x;
            field.y = y;
            field.selectable = false;
            field.mouseEnabled = false;
            return field;
        }
    }
}
