// Makes a photo small enough to wait on a phone and to send over a weak signal, but still easy to read.
// Drawing it again also removes what the camera hid in the file, such as the owner's name.
const LONGEST = [1500, 1200, 900]; // pixels
const ENOUGH = 330 * 1000; // characters, about 250 KB

const load = (file) => new Promise((resolve, reject) => {
    const address = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => { URL.revokeObjectURL(address); resolve(image); };
    image.onerror = () => { URL.revokeObjectURL(address); reject(new Error('This is not a photo.')); };
    image.src = address;
});

export async function shrinkPhoto(file) {
    const image = await load(file);
    let text = '';
    for (const longest of LONGEST) {
        const share = Math.min(longest / Math.max(image.naturalWidth, image.naturalHeight), 1);
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(image.naturalWidth * share);
        canvas.height = Math.round(image.naturalHeight * share);
        const pen = canvas.getContext('2d');
        pen.fillStyle = '#fff'; // behind pictures that are see-through
        pen.fillRect(0, 0, canvas.width, canvas.height);
        pen.drawImage(image, 0, 0, canvas.width, canvas.height);
        text = canvas.toDataURL('image/jpeg', 0.7);
        if (text.length <= ENOUGH) break;
    }
    return text;
}
