# Scene Command

Type a command inside Blender, in English or Arabic, and Claude changes the open scene while you watch.

[العربية](#العربية)

![Three commands typed in the command bar, each changing the scene](images/demo-en.gif)

*This demo uses prepared replies and rendered pictures of the scene. The command bar and the changes come from the add-on itself. Real replies take longer. [Watch it as a video](images/demo-en.mp4).*

This is an independent project. It is not made or endorsed by Anthropic or the Blender Foundation.

## What you need

- Blender 4.5 or newer.
- [Claude Code](https://code.claude.com/docs/en/setup) on the same computer, signed in with your own Claude account. The add-on starts the Claude Code you installed and never sees your password. Your commands count toward your own plan.
- If `ANTHROPIC_API_KEY` is set on your computer, Claude Code may bill that key instead of your plan. You can turn this off in the add-on's preferences.

## Install

1. Download [scene_command-1.1.0.zip](dist/scene_command-1.1.0.zip). Do not unzip it.
2. In Blender, open **Edit > Preferences > Add-ons**, click the arrow at the top right, choose **Install from Disk**, and pick the zip.

   ![Install from Disk in the menu at the top right](images/install-1-menu.png)

   Scene Command then appears in the list, already switched on.

   ![Scene Command in the list of add-ons](images/install-2-enabled.png)

3. In the 3D view press **N** and open the **Scene Command** tab.

   ![The panel on the right and the command bar at the bottom](images/panel-en.png)

4. If Claude Code is missing, the panel shows buttons to install it and sign in. They work on Windows only. On macOS and Linux, follow the [setup page](https://code.claude.com/docs/en/setup), then run `claude auth login` in a terminal.

## Use

Press **Type a command**, write what you want, and press Enter. For example:

- `Make the cube twice as big and move it to the right`
- `Slow the ring down to half speed`
- `Move the camera closer`

![A word selected with a double-click](images/bar-en.png)

| In the command bar | |
|---|---|
| Click | Put the cursor there |
| Drag, or Shift and click | Select text |
| Double-click | Select a word |
| Backspace or Delete | Delete the selection |
| Ctrl A, C, X, V | Select all, copy, cut, paste |

**Undo** takes back the last change. **Original** brings back everything that was moved, resized, retimed or recoloured through the built-in actions. The language switch at the top of the panel changes the buttons and the replies.

## Before you use it

- **It runs code written by an AI in your open file.** The code is checked first, and code that asks for files, the network or Blender's preferences is refused. That check catches mistakes, but it is not a security sandbox. Save your file before you start.
- **What is sent to Claude:** your command, the file's name, and a summary of the scene (names, sizes and positions of objects, cameras and glowing materials). Not the file itself.

## Tested

Version 1.1.0: installing, the command bar and the code check, with automated tests in Blender 5.3.1 on Linux without a window, and in a Blender 5.2.1 window on Windows (installing, typing, selecting with the mouse and deleting, in both languages). Version 1.0.0 was used with real replies on Windows with Blender 5.2.1. macOS has not been tested.

## License

[GPL-3.0-or-later](LICENSE)

---

<div dir="rtl">

## العربية

اكتب أمرك داخل بلندر، بالعربي أو بالإنجليزي، وClaude يغيّر المشهد المفتوح وأنت تشوف التغيير مباشرة.

![ثلاثة أوامر تُكتب في الشريط ويتغير المشهد بعد كل أمر](images/demo-ar.gif)

*هذا العرض بردود جاهزة وصور مُخرَجة للمشهد، أما شريط الكتابة والتغييرات فمن الإضافة نفسها. الرد الحقيقي يأخذ وقتاً أطول. [شاهده كفيديو](images/demo-ar.mp4).*

هذا مشروع مستقل، وليس من إنتاج Anthropic أو مؤسسة Blender ولا بدعم منهما.

### المتطلبات

- بلندر 4.5 أو أحدث.
- برنامج [Claude Code](https://code.claude.com/docs/en/setup) على نفس الحاسبة، مع تسجيل الدخول بحسابك في Claude. الإضافة تشغّل البرنامج المنصّب عندك ولا ترى كلمة السر، والأوامر تُحسب من باقتك.
- إذا كان `ANTHROPIC_API_KEY` مضبوطاً على حاسبتك، فقد يحسب Claude Code التكلفة على هذا المفتاح بدل باقتك. يمكنك إيقاف ذلك من إعدادات الإضافة.

### التنصيب

1. نزّل الملف [scene_command-1.1.0.zip](dist/scene_command-1.1.0.zip) ولا تفك ضغطه.
2. في بلندر افتح **Edit > Preferences > Add-ons**، اضغط السهم أعلى اليمين، اختر **Install from Disk**، ثم اختر الملف.

   ![خيار Install from Disk في القائمة أعلى اليمين](images/install-1-menu.png)

   بعدها تظهر Scene Command في القائمة وهي مفعّلة.

   ![Scene Command في قائمة الإضافات](images/install-2-enabled.png)

3. في نافذة المشهد اضغط حرف **N** وافتح تبويب **Scene Command**.
4. من أعلى اللوحة اختر **عربي**.

   ![اللوحة على اليمين وشريط الكتابة في الأسفل](images/panel-ar.png)

5. إذا لم يكن Claude Code منصّباً، تظهر أزرار التنصيب وتسجيل الدخول، وهي تعمل على ويندوز فقط. على ماك ولينكس نصّبه من [صفحة التنصيب](https://code.claude.com/docs/en/setup)، ثم اكتب `claude auth login` في الطرفية. الإضافة لم تُجرَّب على ماك بعد.

### الاستخدام

اضغط **اكتب أمر لكلود**، اكتب ما تريد، ثم اضغط Enter. مثلاً:

- `كبر المكعب مرتين وحركه لليمين`
- `خلي الحلقة أبطأ`
- `قرب الكاميرا`

![كلمة محددة بضغطتين](images/bar-ar.png)

ضغطة بالماوس تضع المؤشر، والسحب يحدد النص، والضغط مرتين يحدد الكلمة، وBackspace يحذف المحدد. زر **تراجع** يلغي آخر تغيير، وزر **الأصل** يرجّع ما تغيّر بالأوامر الجاهزة من مكان وحجم وتوقيت ولون.

### قبل الاستخدام

- **الإضافة تشغّل كوداً يكتبه ذكاء اصطناعي داخل ملفك المفتوح.** يُفحص الكود أولاً، ويُرفض إذا طلب الملفات أو الشبكة أو إعدادات بلندر. هذا الفحص يمنع الأخطاء لكنه ليس حماية أمنية كاملة، فاحفظ ملفك قبل البدء.
- **ما يُرسل إلى Claude:** أمرك، واسم الملف، وملخص المشهد (أسماء العناصر وأحجامها وأماكنها والكاميرات والمواد المضيئة). الملف نفسه لا يُرسل.

### الرخصة

[GPL-3.0-or-later](LICENSE)

</div>
