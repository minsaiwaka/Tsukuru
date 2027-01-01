/*:
 * @plugindesc Tsukuru • Title, menus, messages and keyboard controls
 * @param Layout
 * @type string
 * @default {}
 * @help Customize in Tsukuru. Keep this plugin below UI base plugins.
 */
(function () {
    'use strict';
    var cfg;
    try { cfg = JSON.parse(PluginManager.parameters('TsukuruInterface').Layout); }
    catch (_) { return; }
    if (!cfg || !cfg.title) return;
    function limit(n, lo, hi) { return Math.max(lo, Math.min(n, hi)); }
    function hook(proto, key, fn) {
        var prior = proto[key];
        if (typeof prior !== 'function') return;
        proto[key] = function () { return fn.call(this, prior, arguments); };
    }
    function place(w, width, height, x, y) {
        width = limit(width, 1, Graphics.boxWidth);
        height = limit(height, 1, Graphics.boxHeight);
        var xx = Math.round((Graphics.boxWidth - width) * x / 100);
        var yy = Math.round((Graphics.boxHeight - height) * y / 100);
        var resized = w.width !== width || w.height !== height;
        w.move(xx, yy, width, height);
        if (resized) w.createContents();
        return resized;
    }
    function skin(w) {
        w.opacity = cfg.frame ? 255 : 0;
        w.backOpacity = cfg.opacity;
        if (w.setTone) w.setTone(cfg.tone[0], cfg.tone[1], cfg.tone[2]);
    }
    function decorate(klass, title) {
        var proto = klass.prototype;
        hook(proto, 'makeCommandList', function (prior, args) {
            var result = prior.apply(this, args);
            var names = title ? cfg.labels : cfg.menuLabels;
            this._list.forEach(function (item) {
                if (Object.prototype.hasOwnProperty.call(names, item.symbol) && names[item.symbol])
                    item.name = names[item.symbol];
            });
            return result;
        });
        hook(proto, 'drawItem', function (prior, args) {
            var i = args[0], rect = this.itemRect(i);
            var b = this.contents, alpha = b.paintOpacity;
            b.paintOpacity = this.isCommandEnabled(i) ? cfg.opacity : Math.floor(cfg.opacity / 2);
            b.fillRect(rect.x, rect.y + 2, rect.width, rect.height - 4, cfg.button);
            b.paintOpacity = alpha;
            b.fillRect(rect.x, rect.y + 3, 3, rect.height - 6, cfg.accent);
            var size = b.fontSize;
            b.fontSize = cfg.font;
            try { return prior.apply(this, args); }
            finally { b.fontSize = size; }
        });
        proto.itemTextAlign = function () { return 'center'; };
        hook(proto, 'resetTextColor', function (prior, args) {
            prior.apply(this, args);
            this.changeTextColor(cfg.text);
        });
        hook(proto, 'updateTone', function (prior, args) {
            prior.apply(this, args);
            skin(this);
        });
    }
    decorate(Window_TitleCommand, true);
    decorate(Window_MenuCommand, false);
    hook(Scene_Title.prototype, 'createCommandWindow', function (prior, args) {
        var result = prior.apply(this, args), w = this._commandWindow;
        place(w, cfg.title.width, w.height, cfg.title.x, cfg.title.y);
        skin(w); w.refresh(); w.updateCursor && w.updateCursor();
        return result;
    });
    hook(Scene_Menu.prototype, 'create', function (prior, args) {
        var result = prior.apply(this, args);
        var w = this._commandWindow, s = this._statusWindow, g = this._goldWindow;
        if (!w || !s || !g) return result;
        var side = cfg.right ? 100 : 0, width = limit(cfg.menuWidth, 120, Graphics.boxWidth / 2);
        var resize = function (v, wid, x) {
            var y = v.y;
            place(v, wid, v.height, x, 0); v.y = y; v.refresh();
            if (v.updateCursor) v.updateCursor();
        };
        resize(w, width, side); resize(g, width, side);
        resize(s, Graphics.boxWidth - width, 100 - side);
        skin(w); return result;
    });
    hook(Window_Message.prototype, 'updatePlacement', function (prior, args) {
        var result = prior.apply(this, args);
        var y = cfg.messageY < 0 ? this._positionType * 50 : cfg.messageY;
        if(message){
            var r=box(message), resized=this.width!==r.w || this.height!==r.h;
            this.move(r.x,r.y,r.w,r.h);
            if(resized)this.createContents();
        } else place(this, Math.floor(Graphics.boxWidth * cfg.messageWidth / 100), this.height, 50, y);
        if (this._goldWindow) this._goldWindow.y = this.y > 0 ? 0 : Graphics.boxHeight - this._goldWindow.height;
        if (this._nameBoxWindow && this._nameBoxWindow.updatePlacement) this._nameBoxWindow.updatePlacement();
        return result;
    });
    hook(Window_Message.prototype, 'resetFontSettings', function (prior, args) {
        var result = prior.apply(this, args);
        this.contents.fontSize = cfg.messageFont;
        this.contents.textColor = cfg.text; return result;
    });
    hook(Window_Message.prototype, 'updateTone', function (prior, args) {
        var result = prior.apply(this, args);
        this.setTone(cfg.tone[0], cfg.tone[1], cfg.tone[2]);
        this.backOpacity = cfg.opacity;
        return result;
    });
    Object.keys(cfg.keys).forEach(function (k) {
        var key = Number(cfg.keys[k]);
        if (['ok','cancel','menu','shift','pageup','pagedown'].indexOf(k) !== -1 &&
            key >= 65 && key <= 90) Input.keyMapper[key] = k;
    });
    // Keep the engine's command window alive for handlers, enablement, gamepads and saves.
    var art = cfg.scenes || {};
    var start = art.start || [], menu = art.menu || [], dialog = art.dialogue || [];
    var message = dialog.filter(function (v) { return v.kind === 'message'; })[0];
    function box(v) {
        var x = Graphics.boxWidth / 816, y = Graphics.boxHeight / 624;
        return {x:Math.round(x*v.x),y:Math.round(y*v.y),w:Math.round(x*v.w),h:Math.round(y*v.h)};
    }
    function rounded(b, color, radius, outline) {
        var c=b.context||b._context, x=outline?2:0, w=b.width-x,h=b.height-x;
        var r=limit(radius,0,Math.max(0,Math.min(w-x,h-x)/2));
        c.save(); c.beginPath(); c.moveTo(x+r,x);
        c.arcTo(w,x,w,h,r); c.arcTo(w,h,x,h,r); c.arcTo(x,h,x,x,r); c.arcTo(x,x,w,x,r);
        c.closePath();
        if (outline) {c.lineWidth=3; c.strokeStyle=color; c.stroke();}
        else {c.fillStyle=color; c.fill();}
        c.restore();
        if (b._setDirty) b._setDirty();
        else if (b.baseTexture) b.baseTexture.update();
    }
    function dynamic(s) {
        return s.replace(/\{(title|actor|hp|gold|map)\}/g,function(_,key){
            if(key==='title') return $dataSystem.gameTitle;
            if(!$gameParty) return '';
            if(key==='gold') return String($gameParty.gold());
            if(key==='map') return $gameMap ? $gameMap.displayName() : '';
            var a=$gameParty.leader();
            return a ? (key==='hp' ? String(a.hp)+' / '+a.mhp : a.name()) : '';
        });
    }
    function makeArt(scene,rows,win,behind) {
        var root=new Sprite();
        root.x=Math.round((Graphics.width-Graphics.boxWidth)/2);
        root.y=Math.round((Graphics.height-Graphics.boxHeight)/2);
        if(behind) scene.addChildAt(root,scene.getChildIndex(scene._windowLayer));
        else scene.addChild(root);
        var cache=rows.map(function(v){
            var a=box(v), tile=new Sprite(), txt=new Sprite(new Bitmap(a.w,a.h));
            tile.x=a.x;tile.y=a.y;txt.x=a.x;txt.y=a.y;
            root.addChild(tile);root.addChild(txt);
            var normal=v.picture?ImageManager.loadPicture(v.picture):null;
            var hover=v.focusPicture?ImageManager.loadPicture(v.focusPicture):null;
            var state=null;
            return function(){
                var i=v.action && win ? win.findSymbol(v.action) : -1;
                var on=i>=0 && win.index()===i, disabled=v.action && (i<0 || !win.isCommandEnabled(i));
                var now=on?'on':disabled?'disabled':'idle';
                if(state===now) return;
                state=now;
                var b=txt.bitmap, pic=(on && hover)||normal, kind=v.kind;
                var accent=v.focus||'#B7754F',rad=(v.radius===undefined?8:v.radius)*Graphics.boxWidth/816;
                b.clear();tile.visible=!!pic;
                tile.opacity=txt.opacity=Math.round((v.alpha===undefined?255:v.alpha)*(disabled?0.42:1));
                if(pic){
                    tile.bitmap=pic;
                    pic.addLoadListener(function(image){
                        if(tile.bitmap===image && tile.parent){tile.scale.x=a.w/image.width;tile.scale.y=a.h/image.height;}
                    });
                }else if(kind==='panel'||kind==='button'||kind==='message'){
                    rounded(b,on?accent:(v.fill||'#294D46'),rad,false);
                }
                if(on && !hover && (kind==='hotspot'||pic)) rounded(b,accent,rad,true);
                if(kind==='text'||kind==='button'){
                    b.fontSize=Math.round((v.size||24)*Graphics.boxHeight/624);
                    b.fontBold=!!v.bold;b.outlineWidth=0;b.textColor=v.ink||'#FFF6E0';
                    if($gameSystem.mainFontFace) b.fontFace=$gameSystem.mainFontFace();
                    b.drawText(dynamic(v.text||(i>=0?win.commandName(i):'')),0,0,a.w,a.h,v.align||'center');
                }
            };
        });
        root.redraw=function(){cache.forEach(function(draw){draw();});};
        root.redraw();scene._tsukuruArt=root;
        return root;
    }
    function commands(klass, rows) {
        if(!rows.length) return;
        var buttons=rows.filter(function(v){return !!v.action;});
        hook(klass.prototype,'makeCommandList',function(prior,args){
            prior.apply(this,args);
            var list=this._list;
            this._list=buttons.map(function(v){
                var row=list.filter(function(q){return q.symbol===v.action;})[0];
                if(v.action==='cancel') row={symbol:'cancel',name:'Back',enabled:true,ext:null};
                if(row && v.text && v.kind==='button') row.name=v.text;
                return row;
            }).filter(Boolean);
            if(!this._list.length) this._list=[{symbol:'cancel',name:'Back',enabled:true,ext:null}];
        });
    }
    commands(Window_TitleCommand,start);
    commands(Window_MenuCommand,menu);
    var mouse={x:-1,y:-1,seq:0};
    if(start.length||menu.length) document.addEventListener('mousemove',function(e){
        mouse={x:Graphics.pageToCanvasX(e.pageX),y:Graphics.pageToCanvasY(e.pageY),seq:mouse.seq+1};
    });
    function controls(scene,rows,isMenu){
        var w=scene._commandWindow, root=makeArt(scene,rows,w,false);
        w.alpha=0;w._tsMouse=mouse.seq;
        if(isMenu && scene._cancelButton) scene._cancelButton.visible=false;
        function hit(x,y){
            x-=root.x; y-=root.y;
            for(var i=rows.length-1;i>=0;i--){
                var v=rows[i],b=box(v);
                if(v.action && x>=b.x && x<b.x+b.w && y>=b.y && y<b.y+b.h) return w.findSymbol(v.action);
            }
            return -1;
        }
        w.processTouch=function(){
            if(!this.isOpenAndActive())return;
            if(TouchInput.isCancelled() && this.isCancelEnabled()){this.processCancel();return;}
            var click=TouchInput.isTriggered();
            if(!click && this._tsMouse===mouse.seq) return;
            this._tsMouse=mouse.seq;
            var i=click?hit(TouchInput.x,TouchInput.y):hit(mouse.x,mouse.y);
            if(i<0)return;
            if(this.index()!==i){this.select(i);SoundManager.playCursor();}
            if(click) this.processOk();
        };
        function move(dx,dy,wrap){
            var idx=w.index(), best=-1,score=Infinity;
            function center(i){
                var v=rows.filter(function(l){return l.action===w.commandSymbol(i);})[0];
                return v?[v.x+v.w/2,v.y+v.h/2]:[0,0];
            }
            var origin=center(idx);
            for(var i=0;i<w.maxItems();i++){
                if(i===idx)continue;
                var point=center(i),x=point[0]-origin[0],y=point[1]-origin[1];
                var forward=x*dx+y*dy,side=Math.abs(dx*y-dy*x);
                var distance=forward+side*2;
                if(forward>0 && distance<score){score=distance;best=i;}
            }
            if(best>=0)w.select(best);
            else if(wrap)w.select((idx+dx+dy+w.maxItems())%w.maxItems());
        }
        w.cursorDown=function(wrap){move(0,1,wrap);};
        w.cursorUp=function(wrap){move(0,-1,wrap);};
        w.cursorLeft=function(wrap){move(-1,0,wrap);};
        w.cursorRight=function(wrap){move(1,0,wrap);};
        var update=w.update;
        function refresh(){
            var party=isMenu && scene._statusWindow && scene._statusWindow.active;
            if(isMenu){
                if(scene._goldWindow) scene._goldWindow.visible=false;
                if(scene._statusWindow) scene._statusWindow.visible=!!party;
            }
            root.visible=!party;
            root.alpha=w.openness/255;
            root.redraw();
        }
        w.update=function(){update.call(this);refresh();};
        refresh();
    }
    if(start.length) {
        hook(Scene_Title.prototype,'createBackground',function(){
            this._backSprite1=new Sprite(new Bitmap(1,1));this._backSprite2=new Sprite(new Bitmap(1,1));
            this.addChild(this._backSprite1);this.addChild(this._backSprite2);
        });
        Scene_Title.prototype.drawGameTitle=function(){};
        hook(Scene_Title.prototype,'createCommandWindow',function(prior,args){
            prior.apply(this,args);controls(this,start,false);
        });
    }
    if(menu.length) hook(Scene_Menu.prototype,'create',function(prior,args){
        prior.apply(this,args);controls(this,menu,true);
    });
    if(message){

        hook(Window_Message.prototype,'resetFontSettings',function(prior,args){
            prior.apply(this,args);this.contents.fontSize=Math.round((message.size||24)*Graphics.boxHeight/624);
            this.contents.textColor=message.ink||'#FFF6E0';
        });
        hook(Window_Message.prototype,'updateBackground',function(){
            this.opacity=0;if(this.hideBackgroundDimmer)this.hideBackgroundDimmer();
        });
        hook(Window_Message.prototype,'update',function(prior,args){
            prior.apply(this,args);
            var scene=SceneManager._scene;
            if(!scene || scene._messageWindow!==this || !scene._windowLayer)return;
            var group=scene._tsukuruDialogue;
            if(!group && this.openness>0)group=scene._tsukuruDialogue=makeArt(scene,dialog,null,true);
            if(group){group.visible=this.visible && this.openness>0;group.alpha=this.openness/255;}
        });
    }
})();
