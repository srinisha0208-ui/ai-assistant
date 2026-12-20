
class PCMProcessor extends AudioWorkletProcessor {
    constructor() {
        super();

        this.bufferSize = 4096;
        this.buffer = new Float32Array(this.bufferSize);
        this.bufferIndex = 0;
    }

    process(inputs, outputs) {
        const input = inputs[0];

        if (!input || !input[0]) {
            return true;
        }

        const inputData = input[0];

        for (let i = 0; i < inputData.length; i++) {
            this.buffer[this.bufferIndex++] = inputData[i];

            if (this.bufferIndex === this.bufferSize) {
                const audioChunk = this.buffer;

                this.port.postMessage(
                    audioChunk,
                    [audioChunk.buffer]
                );

                this.buffer = new Float32Array(this.bufferSize);
                this.bufferIndex = 0;
            }
        }

        return true;
    }
}

registerProcessor("pcm-processor", PCMProcessor);
