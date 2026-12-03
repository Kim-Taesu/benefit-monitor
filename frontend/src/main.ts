import { createApp } from 'vue';
import App from './App.vue';
import './style.css';

if (location.hostname === 'kim-taesu.github.io') {
  document.getElementById('previous-address-notice')?.removeAttribute('hidden');
}

createApp(App).mount('#app');
