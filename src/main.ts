import { createApp } from 'vue'
import { createI18n } from 'vue-i18n'
import { ElIcon } from 'element-plus'
import 'element-plus/theme-chalk/el-icon.css'
import App from './App.vue'
import './styles/main.css'

const i18n = createI18n({ legacy: false, locale: 'zh', fallbackLocale: 'en', messages: {} })

createApp(App).use(i18n).component('el-icon', ElIcon).mount('#app')
