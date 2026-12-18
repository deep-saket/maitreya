class PCMCapture extends AudioWorkletProcessor {
  process(inputs, outputs) {
    const channel=inputs[0]?.[0];
    if(channel)this.port.postMessage(channel.slice());
    for(const output of outputs)for(const ch of output)ch.fill(0);
    return true;
  }
}
registerProcessor('pcm-capture',PCMCapture);
