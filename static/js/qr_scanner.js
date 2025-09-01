// Simple camera QR scanner using jsQR (https://github.com/cozmo/jsQR) loaded via CDN in template
// The template will include this script and the jsQR CDN script.
(function(){
  window.initScanner = function(videoElemId, canvasElemId, resultInputId){
    const video = document.getElementById(videoElemId);
    const canvas = document.getElementById(canvasElemId);
    const resultInput = document.getElementById(resultInputId);
    const ctx = canvas.getContext('2d');
    let streaming = false;
    navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } }).then(stream => {
      video.srcObject = stream;
      video.setAttribute('playsinline', true);
      video.play();
      requestAnimationFrame(tick);
    }).catch(err => {
      console.error('getUserMedia error', err);
      alert('Nie można uzyskać dostępu do kamery: ' + err.message);
    });

    function tick(){
      if(video.readyState === video.HAVE_ENOUGH_DATA){
        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
        try {
          const imageData = ctx.getImageData(0,0,canvas.width,canvas.height);
          const code = jsQR(imageData.data, imageData.width, imageData.height);
          if(code){
            // we found a QR code - put value into result input and submit form automatically
            resultInput.value = code.data;
            // try to stop camera tracks
            try {
              video.srcObject.getTracks().forEach(t=>t.stop());
            } catch(e){}
            // auto-submit if inside a form
            const form = resultInput.form;
            if(form){
              form.submit();
            }
            return;
          }
        } catch(e){ /* some browsers may throw on cross-origin canvas */ }
      }
      requestAnimationFrame(tick);
    }
  };
})();
