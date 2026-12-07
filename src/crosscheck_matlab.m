function crosscheck_matlab(directory)
% Compare the same full-size linear floating-point ROIs using Image Processing Toolbox.
data = load(fullfile(directory, 'images.mat'), 'images');
[height,width,n] = size(data.images);
index = (1:n)';
matlab50 = zeros(n,1);
angle = zeros(n,1);
confidence = false(n,1);
for k = 1:n
    t = measureSharpness(data.images(:,:,k), [1 1 width-1 height-1]);
    matlab50(k) = t.MTF50(1);
    angle(k) = t.slopeAngle(1);
    confidence(k) = t.confidenceFlag(1);
end
writetable(table(index,matlab50,angle,confidence), fullfile(directory,'cross.csv'));
end
