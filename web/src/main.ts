import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import './styles.css'
import './comparison.css'
import './workbench.css'
import './classifiers.css'

createApp(App).use(createPinia()).use(router).mount('#app')
