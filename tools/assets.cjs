const fs=require('node:fs')
const dest="buyerrehearsal/static/"
const lucide=require("lucide")
const names="House BookOpen BookOpenCheck Users ChartNoAxesColumn Video Flame LogIn ArrowRight ChevronRight ChevronDown ChevronLeft Check CheckCheck CircleCheck Circle X Mic MicOff Camera CameraOff Send MessageCircle Target Clock Clock3 Calendar CalendarDays CalendarPlus Headphones Trophy Sparkles AudioLines User UserRound Settings RefreshCw RotateCcw Play Star Activity ListChecks Trash2 Plus Volume2 PhoneOff Lock Pencil Award Zap Compass CircleHelp ArrowUpRight GraduationCap Speech MessagesSquare MonitorPlay NotebookPen Lightbulb CheckCircle2 Hand Bell MoreHorizontal CirclePlay Timer Flag TrendingUp Heart LineChart BadgeCheck BarChart3 Layers CircleUserRound".split(" ")
const icons={}
for(const name of names) {
 const node=lucide.icons[name]?.[2]
 if(!node)continue
 icons[name]=node.map(([tag,attr])=>'<'+tag+' '+Object.entries(attr).map(([k,v])=>k+'="'+v+'"').join(' ')+' />').join('')
}
fs.writeFileSync(dest+'icons.js','window.icons='+JSON.stringify(icons))
for(const subset of ['cyrillic','latin']){
 const file='manrope-'+subset+'-wght-normal.woff2'
 fs.copyFileSync('node_modules/@fontsource-variable/manrope/files/'+file,dest+file)
}
for (const [dir,file] of [['lucide','lucide'],['@fontsource-variable/manrope','manrope']]){
 const root='node_modules/'+dir+'/'
 const license=fs.readdirSync(root).find(n=>/^license/i.test(n))
 if(license)fs.copyFileSync(root+license,dest+file+'-LICENSE.txt')
}
